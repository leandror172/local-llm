"""A person's slip in a hand-written line is answered in words — never by a traceback, by "report this", by a wrong
output or by silence (T-282, T-283, T-284; the user's two rulings of 2026-12-29).

Each story makes ONE slip in a world that works, and asks for a refusal that names the file, the key and the right
form. The control beside it is the same world without the slip. The rules live at the loaders, so schema 1 is refused
too: an exception to AB-D37 (1), for files that were already wrong.
"""
from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc
from sessiontracking.arcs import cli as arc_cli
from sessiontracking.entry import what_is_no_entry
from sessiontracking.handoff import cli as handoff_cli
from sessiontracking.handoff.payload import PayloadError, parse
from sessiontracking.register import RegistryError, load_register
from sessiontracking.resume import cli as resume_cli
from sessiontracking.store import cli as store_cli
from sessiontracking.resume.config import ResumeConfigError, load_resume_config

ARC = "alpha"
REGISTER = """\
version: 2
roles:
  status: {scope: shared, file: context.md, locator: {type: ref_block, key: status}, write_mode: replace}
  done: {scope: shared, file: tasks.md, locator: {type: checklist, scope: file}, write_mode: checkoff}
  arc-next: {scope: arc, file: "arcs/{arc}/context.md", locator: {type: ref_block, key: next}, write_mode: replace}
"""
CONTEXT = "# Shared\n\n<!-- ref:status -->\nall is well\n<!-- /ref:status -->\n"
ENTRY = "---\nhandle: {handle}\ntitle: T\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  s\n---\n"
PAYLOAD = "---\nsession_title: Next\ncheckoffs: {ticks}\n---\n## role: log-entry\n\n### summary\ns\n\n### what_was_done\n- w\n"
STRAY = "2026-12-24-notes.md"


# ---- the world ------------------------------------------------------------------------------------------------------

class Project:
    """A committed project tracked in `.tracking/`, on the branch of its open arc ``alpha`` (key ``ZA``)."""

    def __init__(self, root: Path, capsys):
        self.root, self.tracking, self.capsys = root, root / ".tracking", capsys
        meta = ArcMeta(key="ZA", status="open", branch="alpha", created=date(2026, 1, 1))
        self.write({"handoff/registry.yaml": REGISTER, "context.md": CONTEXT, "tasks.md": "- [ ] T-1 a task\n",
                    "resume.yaml": "version: 1\nsteps:\n  - {kind: region, role: status}\n", ".gitignore": "local/\n",
                    f"arcs/{ARC}/arc.yaml": dump_arc(meta),
                    f"arcs/{ARC}/context.md": "<!-- arc:next -->\n<!-- /arc:next -->\n"})
        self.git("init", "-q", "-b", "alpha")
        for key, value in (("user.name", "t"), ("user.email", "t@localhost"), ("core.autocrlf", "false")):
            self.git("config", key, value)
        self.commit()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def write(self, files: dict) -> None:
        for name, text in files.items():
            path = self.tracking / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", errors="surrogateescape")

    def commit(self) -> None:
        self.git("add", ".tracking")
        self.git("commit", "-q", "--allow-empty", "-m", "as it stands")

    def hands_off(self, *, arc=ARC, ticks: str = "[]") -> dict:
        """The answer of the stage, and of the promote when the stage passes."""
        staged = self.stages(arc=arc, ticks=ticks)
        return self.asks(handoff_cli.main, "--id", staged["handle"]) if staged["status"] == "stage_ok" else staged

    def stages(self, *, arc=ARC, ticks: str = "[]") -> dict:
        text = PAYLOAD.format(ticks=ticks) + ("" if arc else "\n### next\n- n\n")
        payload = self.root.parent / "payload.md"
        payload.write_text(text, encoding="utf-8")
        return self.asks(handoff_cli.main, "--payload", str(payload), *(["--arc", arc] if arc else []))

    def asks(self, command, *args: str) -> dict:
        command([*args, "--repo-root", str(self.root)] if command is store_cli.main else ["--repo-root", str(self.root), *args])
        return json.loads(self.capsys.readouterr().out)

    def summary(self, *args: str) -> tuple:
        code = resume_cli.main(["--repo-root", str(self.root), *args])
        said = self.capsys.readouterr()
        return code, said.out, said.err


@pytest.fixture
def project(tmp_path, capsys):
    root = tmp_path / "project"
    root.mkdir()
    return Project(root, capsys)


# ---- T-282: the file the next entry is counted from -----------------------------------------------------------------

@pytest.mark.parametrize("name, text", [(STRAY, "notes\n"), ("2026-12-24-export.txt", "an export\n"),
                                        ("2026-12-24-scan.md", "\udcff\udcfe"),
                                        ("002-second.md", "<<<<<<< HEAD\n" + ENTRY.format(handle="ZA#2"))],
                         ids=["a-dated-note", "a-dated-export", "no-text", "a-damaged-entry"])
def test_a_handoff_on_an_arc_is_refused_by_a_file_that_would_set_its_number_and_is_no_entry(project, name, text):
    project.write({f"arcs/{ARC}/sessions/001-first.md": ENTRY.format(handle="ZA#1"), f"arcs/{ARC}/sessions/{name}": text})
    project.commit()
    before = project.git("rev-parse", "HEAD")

    answer = project.hands_off()

    assert answer["status"] == "tracking_error" and name in answer["reason"], answer
    assert "move it out of" in answer["reason"] and "if it is one, mend it" in answer["reason"], answer
    assert project.git("rev-parse", "HEAD") == before


def test_a_byte_order_mark_in_the_newest_entry_is_named_since_an_editor_does_not_show_it(tmp_path):
    (tmp_path / "001-first.md").write_text("\ufeff" + ENTRY.format(handle="ZA#1"), encoding="utf-8")

    assert "byte-order mark" in what_is_no_entry(tmp_path, 1)[1]


def test_an_entry_the_disk_will_not_give_is_refused_in_words(tmp_path, monkeypatch):
    (tmp_path / "001-first.md").write_text(ENTRY.format(handle="ZA#1"), encoding="utf-8")

    def denied(path):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr("sessiontracking.entry.fileio.read_text", denied)

    assert what_is_no_entry(tmp_path, 1) == ("001-first.md", "it cannot be read: Permission denied")


def test_outside_an_arc_it_is_refused_as_no_entry_and_never_told_to_write_it_in_latest(project):
    project.git("switch", "-q", "-c", "elsewhere")
    project.write({"sessions/LATEST": "007-old\n", f"sessions/{STRAY}": "notes\n"})
    project.commit()

    answer = project.hands_off(arc=None)

    assert answer["status"] == "tracking_error" and STRAY in answer["reason"], answer
    assert "LATEST" not in answer["reason"], "its remedy, followed, committed entry 2027"


@pytest.mark.parametrize("files", [{"001-first.md": ENTRY.format(handle="ZA#1")},
                                   {"001-first.md": "damaged\n", "002-second.md": ENTRY.format(handle="ZA#2")},
                                   {"002-second.md": ENTRY.format(handle="ZA#2"), "002-second-LAPTOP.md": "a copy\n"}],
                         ids=["entries-alone", "a-damaged-older-entry", "a-copy-of-the-newest"])
def test_a_file_that_does_not_set_the_number_stops_nothing(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")

    assert what_is_no_entry(tmp_path, max(int(name[:3]) for name in files)) is None


def test_a_write_cut_off_stays_a_skipped_number(tmp_path):
    (tmp_path / "003-third.md.st-tmp").write_text("half", encoding="utf-8")

    assert what_is_no_entry(tmp_path, 3) is None


# ---- T-283: a tick that is not a list -------------------------------------------------------------------------------

@pytest.mark.parametrize("ticks", ["T-1", "[T-1]  # done", "[T-1", "T-1]", "T-1, T-2"],
                         ids=["bare", "a-comment-after", "never-closed", "never-opened", "bare-list"])
def test_a_checkoffs_line_that_is_no_bracketed_list_is_refused_and_shown_its_form(project, ticks):
    answer = project.hands_off(ticks=ticks)

    assert answer["status"] == "validation_failed", answer
    assert ticks in answer["reason"] and "`checkoffs: [T-1, T-2]`" in answer["reason"], answer


@pytest.mark.parametrize("arc", [ARC, None], ids=["on-an-arc", "outside-any"])
def test_a_run_an_older_version_staged_with_the_slip_is_refused_at_promote_and_the_way_out_works(project, arc):
    if arc is None:
        project.git("switch", "-q", "-c", "elsewhere")
    staged = project.stages(arc=arc)
    kept = Path(staged["run_dir"]) / "input.md"
    kept.write_text(kept.read_text().replace("checkoffs: []", "checkoffs: T-1"))

    answer = project.asks(handoff_cli.main, "--id", staged["handle"])

    assert answer["status"] == "validation_failed" and f"`st-handoff --abort {staged['handle']} --repo-root" in answer["reason"], answer
    assert (" --arc alpha --repo-root" if arc else '"<that file>" --repo-root') in answer["reason"], answer
    assert project.asks(handoff_cli.main, "--abort", staged["handle"])["status"] == "aborted"
    assert list((project.tracking / "local/handoff-runs").glob(f"{staged['handle']}*/input.md"))


def test_such_a_run_that_is_committed_already_says_so_and_asks_for_nothing_again(project):
    """The version before stopped between its commit and the renaming of the run's folder."""
    staged = project.stages()
    assert project.asks(handoff_cli.main, "--id", staged["handle"])["status"] == "committed"
    (done,) = (project.tracking / "local/handoff-runs").glob(f"{staged['handle']}*")
    pending = done.rename(Path(staged["run_dir"]))
    (pending / "input.md").write_text((pending / "input.md").read_text().replace("checkoffs: []", "checkoffs: T-1"))

    assert project.asks(handoff_cli.main, "--id", staged["handle"])["status"] == "committed"


def test_on_the_v11_layout_such_a_run_is_refused_in_words_too(tmp_path, capsys):
    """Schema 1's promote is a path of its own — and the one the repositories still on v11 run."""
    root = tmp_path / "v11"
    for name, text in {"handoff/registry.yaml": V1_REGISTER, "session-log.md": V1_LOG, "session-context.md": CONTEXT}.items():
        (root / ".claude" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / ".claude" / name).write_text(text, encoding="utf-8")
    for command in (("init", "-q"), ("config", "user.name", "t"), ("config", "user.email", "t@localhost"), ("add", ".claude"),
                    ("commit", "-q", "-m", "v11")):
        subprocess.run(["git", *command], cwd=root, check=True, capture_output=True)
    (tmp_path / "payload.md").write_text(V1_PAYLOAD.format(ticks="[]"), encoding="utf-8")

    def asks(*arguments):
        handoff_cli.main(["--repo-root", str(root), *arguments])
        return json.loads(capsys.readouterr().out)
    staged = asks("--payload", str(tmp_path / "payload.md"))
    assert staged["status"] == "stage_ok", staged  # the control: this world hands off
    kept = Path(staged["run_dir"]) / "input.md"
    kept.write_text(kept.read_text().replace("checkoffs: []", "checkoffs: T-1"))

    answer = asks("--id", staged["handle"])

    assert answer["status"] == "validation_failed" and "--abort" in answer["reason"], answer
    assert "If `git log` shows its handoff already" in answer["reason"], answer


def test_a_bracketed_tick_ticks(project):
    answer = project.hands_off(ticks="[T-1]")

    assert answer["status"] == "committed" and "done" in answer["regions"], answer
    assert (project.tracking / "tasks.md").read_text() == "- [x] T-1 a task\n"


V1_LOG = "# Session Log\n\n**Current Layer:** x\n**Current Session:** 2026-01-01 — Session 1: One\n\n---\n## 2026-01-01 - Session 1: One\n\n### Next\n- n\n"
V1_REGISTER = """\
version: 1
roles:
  log-entry: {file: .claude/session-log.md, locator: {type: structural, pattern: '^---$', occurrence: 1, position: after}, write_mode: prepend}
  header-current-session: {file: .claude/session-log.md, locator: {type: field, label: Current Session}, write_mode: nomodel}
  header-current-layer: {file: .claude/session-log.md, locator: {type: field, label: Current Layer}, write_mode: nomodel}
"""
V1_PAYLOAD = "---\nsession_title: Next\ncurrent_layer: x\ncheckoffs: {ticks}\n---\n## role: log-entry\n\n### what_was_done\n- w\n\n### next\n- n\n"


@pytest.mark.parametrize("payload, schema", [(V1_PAYLOAD, 1), (PAYLOAD, 2)], ids=["schema-1", "schema-2"])
def test_either_schema_reads_no_tick_as_none_and_refuses_the_slip(payload, schema):
    for ticks in ("", "[]"):
        assert parse(payload.format(ticks=ticks), schema=schema).checkoffs == []

    with pytest.raises(PayloadError, match="is not a list in brackets"):
        parse(payload.format(ticks="T-1"), schema=schema)


# ---- T-284 (27): a role of the register -----------------------------------------------------------------------------

V1_ROLE = "version: 1\nroles:\n  status: {file: a.md, locator: {type: ref_block, key: status}, write_mode: replace}\n"


@pytest.mark.parametrize("register, schema", [(V1_ROLE, 1), (REGISTER, 2)], ids=["schema-1", "schema-2"])
@pytest.mark.parametrize("right, slip, says", [
    ("locator: {type: ref_block, key: status}", "locater: {type: ref_block, key: status}", "unknown key(s) locater"),
    ("{type: ref_block, key: status}", "{type: ref_blok, key: status}", "`type:` is one of ref_block"),
    ("{type: ref_block, key: status}", "{type: ref_block, kye: status}", "a ref_block locator needs `key:`"),
    ("{type: ref_block, key: status}", "status", "`locator:` must be a mapping"),
    ("{type: ref_block, key: status}", "{type: structural, pattern: x}", "needs `occurrence:`, `position:`"),
    ("{type: ref_block, key: status}", "{type: structural, pattern: x, occurrence: 0, position: after}", "1 or more"),
    ("{type: ref_block, key: status}", "{type: structural, pattern: x, occurrence: 1, position: afer}", "before or after"),
    ("{type: ref_block, key: status}", "{type: structural, pattern: '(', occurrence: 1, position: after}", "no regular expression"),
    ("{type: ref_block, key: status}", "{type: field, label: 5}", "is text — quote it"),
    ("status}, write_mode: replace", "status}, write_mode: repalce", "`write_mode:` must be one of replace"),
], ids=["locator-misspelled", "type-misspelled", "key-misspelled", "no-mapping", "structural-short", "structural-zeroth",
        "structural-misplaced", "structural-no-regex", "field-number", "write-mode-misspelled"])
def test_a_slip_in_a_role_is_refused_at_load_naming_the_file_and_the_role(tmp_path, register, schema, right, slip, says):
    path = tmp_path / "registry.yaml"
    path.write_text(register, encoding="utf-8")
    assert "status" in load_register(path, schemas=(schema,))  # the control
    assert register.count(right) == 1
    path.write_text(register.replace(right, slip), encoding="utf-8")

    with pytest.raises(RegistryError) as refused:
        load_register(path, schemas=(schema,))

    assert str(path) in str(refused.value) and "role 'status'" in str(refused.value) and says in str(refused.value)


@pytest.mark.parametrize("role, says", [("3", "must be a mapping, got int"), ("{locator: {type: ref_block, key: k}, write_mode: replace}",
                                        "`file:` must be a path"), ("{file: a.md, locator: {type: ref_block, key: k}}",
                                        "`write_mode:` must be one of")], ids=["no-mapping", "no-file", "no-write-mode"])
def test_a_role_of_schema_1_that_is_not_whole_is_refused_where_regions_are_read(tmp_path, role, says):
    path = tmp_path / "registry.yaml"
    path.write_text(f"version: 1\nroles:\n  status: {role}\n", encoding="utf-8")

    with pytest.raises(RegistryError) as refused:
        load_register(path, whole_roles=True)

    assert "role 'status'" in str(refused.value) and says in str(refused.value), refused.value


def test_a_role_with_no_locator_is_refused_by_each_command_that_reads_regions_and_by_no_other(project):
    project.write({"handoff/registry.yaml": REGISTER.replace("locator: {type: ref_block, key: status}, ", "")})
    project.commit()
    says = "role 'status': `locator:` must be a mapping"

    assert says in project.summary()[2] and says in project.summary("--region", "status")[2]
    assert says in project.hands_off()["reason"]
    assert says in install_check(project)["sentences"][0]
    assert says in project.asks(arc_cli.main, "close", ARC)["reason"]
    assert project.asks(arc_cli.main, "bind", ARC)["status"] == "unchanged"  # it reads no region
    assert "status" in load_register(project.tracking / "handoff/registry.yaml", schemas=(2,))  # st-harvest's load


def test_a_folder_no_arc_can_be_named_as_is_named_by_the_check_and_is_not_this_packages_bug(project):
    project.write({"arcs/{arc}/arc.yaml": "key: ZC\n"})

    contract = install_check(project)

    assert contract["holds"] is False and "arcs: arc name '{arc}'" in contract["sentences"][0], contract


def install_check(project) -> dict:
    """`st-tracking install --check`'s answer about the register."""
    return project.asks(store_cli.main, "install", "--check", "--harness", "claude-code")["register"]


# ---- T-284 (29, 30, 40): a step of resume.yaml ----------------------------------------------------------------------

@pytest.mark.parametrize("arguments, step", [((), "{kind: region, role: done}"), ((ARC,), "{kind: log_next, role: arc-done}")],
                         ids=["region", "log_next"])
def test_a_step_that_names_a_checklist_role_is_refused_in_words(project, arguments, step):
    project.write({"handoff/registry.yaml": REGISTER + '  arc-done: {scope: arc, file: "arcs/{arc}/tasks.md", '
                                                       "locator: {type: checklist}, write_mode: checkoff}\n",
                   f"arcs/{ARC}/tasks.md": "", f"arcs/{ARC}/sessions/001-a.md": ENTRY.format(handle="ZA#1"),
                   "resume.yaml": f"version: 1\nsteps:\n  - {step}\n"})

    code, _, err = project.summary(*arguments)

    assert code != 0 and "is a checklist" in err and "kind: open_tasks" in err and "resume.yaml" in err, err


@pytest.mark.parametrize("step, says", [
    ('{kind: recent_sessions, count: "5"}', "`count:` must be a whole number, 1 or more, got '5'"),
    ("{kind: recent_sessions, count: 0}", "`count:` must be a whole number, 1 or more, got 0"),
    ("{kind: git_log, count: true}", "`count:` must be a whole number, 1 or more, got True"),
    ("{kind: region, role: status, head: -1}", "`head:` must be a whole number, 1 or more, got -1"),
    ("{kind: region, role: status, filters: }", "`filters:` must be a list of quoted text, such as [\"...\"], got None"),
    ('{kind: region, role: status, filters: "^$"}', "`filters:` must be a list of quoted text, such as [\"...\"], got '^$'"),
    ('{kind: region, role: status, filters: ["("]}', "filter '(' is no regular expression"),
    ("{kind: text, lines: hello}", "`lines:` must be a list of quoted text, such as [\"...\"], got 'hello'"),
    ("{kind: text, lines: [1]}", "`lines:` must be a list of quoted text, such as [\"...\"], got [1]"),
    ('{kind: text, lines: ["a {name}"]}', "holds a brace that is not {date}"),
    ('{kind: text, lines: ["a {"]}', "holds a brace that is not {date}"),
    ('{kind: text, lines: ["{date[x]}"]}', "holds a brace that is not {date}"),
    ("{kind: git_status, title: 5}", "`title:` must be text"),
    ("{kind: git_status, title_on_empty: 'no'}", "`title_on_empty:` must be true or false"),
    ("{kind: git_status, heads: 1}", "unknown key(s) heads"),
    ('{kind: region, role: status, filters: ["a{99999999999}"]}', "is no regular expression"),
], ids=["count-text", "count-zero", "count-true", "head-negative", "filters-empty", "filters-text", "filter-no-regex", "lines-text",
        "lines-a-number", "brace-named", "brace-open", "brace-indexed", "title-number", "flag-text", "key-misspelled", "filter-too-large"])
def test_a_value_a_step_would_misread_is_refused_at_load_naming_the_file_and_the_step(tmp_path, step, says):
    path = tmp_path / "resume.yaml"
    path.write_text(f"version: 1\nsteps:\n  - {{kind: git_status}}\n  - {step}\n", encoding="utf-8")

    with pytest.raises(ResumeConfigError) as refused:
        load_resume_config(path)

    assert f"{path}: step 1 (" in str(refused.value) and says in str(refused.value), refused.value


@pytest.mark.parametrize("text, says", [("version: 1\nregistry: 5\nsteps: []\n", "`registry:` must be a path"),
                                        ("version: 1\nsteps:\n  - {kind: [region]}\n", "unknown kind ['region']")],
                         ids=["registry", "kind"])
def test_a_slip_outside_the_steps_values_is_refused_too(tmp_path, text, says):
    path = tmp_path / "resume.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ResumeConfigError) as refused:
        load_resume_config(path)

    assert str(path) in str(refused.value) and says in str(refused.value), refused.value


@pytest.mark.parametrize("step", ["{kind: git_log, count: }", "{kind: region, role: status, head: null}",
                                  "{kind: git_status, title: }", "{kind: git_status, omit_if_empty: }", '{kind: text, lines: ["{date} {{x}}"]}'],
                         ids=["count", "head", "title", "flag", "date-and-doubled-braces"])
def test_a_key_left_blank_takes_its_default_as_it_did(tmp_path, step):
    path = tmp_path / "resume.yaml"
    path.write_text(f"version: 1\nsteps:\n  - {step}\n", encoding="utf-8")

    (loaded,) = load_resume_config(path).steps

    assert (loaded.count, loaded.head, loaded.title) == (None, None, None)


def test_the_same_values_well_written_load(tmp_path):
    path = tmp_path / "resume.yaml"
    path.write_text('version: 1\nsteps:\n  - {kind: recent_sessions, count: 1}\n  - {kind: text, lines: ["a"]}\n'
                    '  - {kind: region, role: status, head: 1, filters: ["^$"]}\n', encoding="utf-8")

    counted, text, region = load_resume_config(path).steps

    assert (counted.count, text.lines, region.head, region.filters) == (1, ("a",), 1, ("^$",))


def test_the_role_block_an_unknown_role_is_told_to_add_loads_as_printed(project):
    project.write({"resume.yaml": "version: 1\nsteps:\n  - {kind: region, role: news}\n"})
    _, _, err = project.summary()
    printed = err[err.index("  news:\n"):err.index("...or drop")]
    pasted = printed.replace("<path-to-the-file-holding-the-block>", "context.md")

    project.write({"handoff/registry.yaml": REGISTER + pasted,
                   "context.md": CONTEXT + "<!-- ref:news -->\nread all about it\n<!-- /ref:news -->\n"})

    code, out, err = project.summary()
    assert code == 0 and "read all about it" in out, err


# ---- T-284 (47): a blank title --------------------------------------------------------------------------------------

@pytest.mark.parametrize("title", ["", "  "], ids=["empty", "spaces"])
@pytest.mark.parametrize("command", ["start", "adopt"])
def test_a_blank_title_is_the_persons_slip_not_this_packages_bug(project, command, title):
    project.git("switch", "-q", "-c", "beta")

    answer = project.asks(arc_cli.main, command, "beta-arc", "--key", "ZB", "--title", title)

    assert answer["status"] == "arc_error" and "--title" in answer["reason"], answer
    assert "report this" not in answer["reason"] and not (project.tracking / "arcs" / "beta-arc").exists()
