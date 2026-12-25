"""The two counting step kinds of a session summary (session-arcs step 2.3; ARC-D17 item 3).

Until this step the shipped resume.yaml ended with two bash `run:` steps. Decided by the user
(2026-12-08), before any code:

- `kind: open_tasks` takes a `role:` and counts the open task lines of what that role covers — an
  append role (a `ref_block`) its block, a checkoff role (a `checklist`) its whole file. Measured on
  the five repos: the block and the file differ everywhere (llm 76 / 91, latent-topic-graph 9 / 31),
  and neither is right for all five, so the repo picks by the role it names;
- `kind: ref_keys` counts the ref blocks of git-TRACKED markdown, as the working tree has them: a
  key counts where its opening marker stands alone on a line (`resume.counts`);
- both are new kinds of resume.yaml `version: 1` — the schema version does not move.

Each prints its `line:`, checked when the config is loaded. An absent block prints the step's
fallback and a block with nothing open prints `0` — the bash step printed `0` for both. Under
register schema 2 a step naming a `scope: arc` role follows step 2.1's rules for a region step:
read from the named arc (its file, or the ref it is read from), skipped whole when no arc is named.

What is counted, and how a line is filled, is tests/test_resume_counts.py. Folders under tmp_path;
a real scratch repository where git is what is asked. Self-contained on purpose — the mutation tool
copies one test file plus conftest.py.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.resume import cli
from sessiontracking.resume.config import ResumeConfigError, Step, load_resume_config
from sessiontracking.resume.steps import Context, StepError, render

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")


def ref(key: str) -> str:
    return f"<!-- ref:{key} -->"


def block(key: str, *lines: str, prefix: str = "ref") -> str:
    """A block as it stands in a file: its two markers, each alone on a line, around ``lines``."""
    return "\n".join([f"<!-- {prefix}:{key} -->", *lines, f"<!-- /{prefix}:{key} -->"]) + "\n"


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


# ── the config: both kinds are version 1's, and a sentence is checked at load ──────────────────


def _config(tmp_path: Path, steps: str) -> Path:
    path = tmp_path / "resume.yaml"
    _put(path, f"version: 1\nsteps:\n{steps}")
    return path


def _refusal(tmp_path: Path, steps: str) -> str:
    with pytest.raises(ResumeConfigError) as refusal:
        load_resume_config(_config(tmp_path, steps))
    return str(refusal.value)


def test_both_kinds_load_under_version_1_and_carry_their_line(tmp_path):
    config = load_resume_config(_config(
        tmp_path,
        '  - kind: open_tasks\n    role: tasks-append\n    line: "{count} pending — see ref:{key}"\n'
        '  - kind: ref_keys\n    line: "{count} ref keys"\n'))

    assert [(step.kind, step.role, step.line) for step in config.steps] == [
        ("open_tasks", "tasks-append", "{count} pending — see ref:{key}"),
        ("ref_keys", None, "{count} ref keys"),
    ]


def test_the_schema_version_did_not_move(tmp_path):
    """User, 2026-12-08: no bump — no repo edits its resume.yaml to keep loading."""
    path = tmp_path / "resume.yaml"
    _put(path, 'version: 2\nsteps:\n  - kind: ref_keys\n    line: "{count}"\n')
    with pytest.raises(ResumeConfigError) as refusal:
        load_resume_config(path)
    assert "understands schema 1" in str(refusal.value)


def test_a_task_count_without_a_role_is_refused(tmp_path):
    message = _refusal(tmp_path, '  - kind: open_tasks\n    line: "{count}"\n')
    assert "step 0 (open_tasks) needs `role:`" in message


@pytest.mark.parametrize("kind, rest", [("open_tasks", "    role: tasks-append\n"), ("ref_keys", "")],
                         ids=["open_tasks", "ref_keys"])
def test_a_counting_step_without_a_line_is_refused(tmp_path, kind, rest):
    message = _refusal(tmp_path, f"  - kind: {kind}\n{rest}")
    assert f"step 0 ({kind}) needs `line:`" in message


@pytest.mark.parametrize("value, type_name", [("7", "int"), ("[a, b]", "list"), ("{count: 1}", "dict")],
                         ids=["int", "list", "dict"])
def test_a_line_that_is_not_text_is_refused(tmp_path, value, type_name):
    message = _refusal(tmp_path, f"  - kind: ref_keys\n    line: {value}\n")
    assert f"step 0 (ref_keys): `line:` must be text, got {type_name}" in message


def test_a_line_naming_a_placeholder_its_step_does_not_fill_is_refused_at_load(tmp_path):
    message = _refusal(tmp_path, '  - kind: text\n    lines: [a]\n'
                                 '  - kind: open_tasks\n    role: tasks-append\n    line: "{count} — see {kye}"\n')
    assert "resume.yaml: step 1 (open_tasks): line " in message
    assert "names the placeholder {kye}, which this step does not fill. It fills: {count}, {key}" in message


def test_the_ref_key_count_has_no_key_to_name(tmp_path):
    message = _refusal(tmp_path, '  - kind: ref_keys\n    line: "{count} keys under {key}"\n')
    assert "step 0 (ref_keys): line " in message
    assert "names the placeholder {key}, which this step does not fill. It fills: {count}" in message


@pytest.mark.parametrize("kind, rest", [("open_tasks", "    role: tasks-append\n"), ("ref_keys", "")],
                         ids=["open_tasks", "ref_keys"])
def test_a_line_without_the_count_is_refused_at_load(tmp_path, kind, rest):
    message = _refusal(tmp_path, f'  - kind: {kind}\n{rest}    line: "items pending"\n')
    assert f"step 0 ({kind}): line 'items pending' never uses {{count}}" in message


# ── open_tasks: what the role covers ─────────────────────────────────────────────────────────

APPEND = {"file": "tasks.md", "locator": {"type": "ref_block", "key": "backlog"}, "write_mode": "append"}
CHECKOFF = {"file": "tasks.md", "locator": {"type": "checklist", "scope": "file"}, "write_mode": "checkoff"}
A_FIELD = {"file": "tasks.md", "locator": {"type": "field", "label": "Current"}, "write_mode": "replace"}
REGISTER = {"tasks-append": APPEND, "tasks-checkoff": CHECKOFF, "header": A_FIELD}

#: Two open lines in the block, four in the file — so the two roles can never print the same number.
TASKS = ("# Tasks\n\n"
         "## An older section\n\n- [ ] T-1 open, filed before the block existed\n- [x] T-2 done\n\n"
         + block("backlog", "- [ ] T-3 open", "- [x] T-4 done", "- [ ] T-5 open") +
         "\n- [ ] T-6 open, after the block\n")
NOTHING_OPEN = "# Tasks\n\n- [ ] T-1 open, outside\n\n" + block("backlog", "- [x] T-4 done")
NO_BLOCK = "# Tasks\n\n- [ ] T-1 open, and no block in the file\n"

PENDING = "  {count} items pending — see ref:{key}"


def _in(tmp_path: Path, tasks) -> Context:
    if tasks is not None:
        _put(tmp_path / "tasks.md", tasks)
    return Context(tmp_path, REGISTER, date="2026-12-08")


def _count_of(role: str, line: str = PENDING, **options) -> Step:
    return Step(kind="open_tasks", role=role, line=line, **options)


def test_an_append_role_counts_the_open_lines_of_its_block(tmp_path):
    assert render(_count_of("tasks-append"), _in(tmp_path, TASKS)) == ["  2 items pending — see ref:backlog"]


def test_a_checkoff_role_counts_the_open_lines_of_its_whole_file(tmp_path):
    step = _count_of("tasks-checkoff", line="  {count} tasks open")
    assert render(step, _in(tmp_path, TASKS)) == ["  4 tasks open"]


def test_a_block_with_nothing_open_prints_zero_not_the_fallback(tmp_path):
    step = _count_of("tasks-append", fallback="(no block)")
    assert render(step, _in(tmp_path, NOTHING_OPEN)) == ["  0 items pending — see ref:backlog"]


def test_an_absent_block_prints_the_fallback_not_zero(tmp_path):
    """The bash step printed `0 items pending` for both; a reader could not tell them apart."""
    step = _count_of("tasks-append", fallback="(no block)")
    assert render(step, _in(tmp_path, NO_BLOCK)) == ["(no block)"]


def test_the_shared_presentation_options_apply(tmp_path):
    step = _count_of("tasks-append", title="── Tasks ──", trailing_blank=True)
    assert render(step, _in(tmp_path, TASKS)) == ["── Tasks ──", "  2 items pending — see ref:backlog", ""]


def test_a_role_the_register_lacks_is_refused_with_the_repair(tmp_path):
    with pytest.raises(StepError) as refusal:
        render(_count_of("ghost"), _in(tmp_path, TASKS))
    assert "'ghost'" in str(refusal.value) and "registry.yaml" in str(refusal.value)


def test_a_missing_task_file_is_a_wrong_path_in_the_register(tmp_path):
    with pytest.raises(StepError) as refusal:
        render(_count_of("tasks-append"), _in(tmp_path, None))
    assert "role 'tasks-append' points at missing file" in str(refusal.value)


def test_a_role_that_is_neither_a_block_nor_a_checklist_is_refused(tmp_path):
    with pytest.raises(StepError) as refusal:
        render(_count_of("header", line="{count}"), _in(tmp_path, TASKS))
    message = str(refusal.value)
    assert "counts the task lines of a block (`ref_block`) or of a whole file (`checklist`)" in message
    assert "role 'header' is located as a 'field'" in message


def test_the_key_placeholder_needs_a_role_that_has_a_block_key(tmp_path):
    with pytest.raises(StepError) as refusal:
        render(_count_of("tasks-checkoff"), _in(tmp_path, TASKS))
    message = str(refusal.value)
    assert "`{key}` is the key of a ref block" in message
    assert "role 'tasks-checkoff' is located as a checklist and has none" in message


# ── open_tasks under register schema 2: step 2.1's rules for an arc's role ───────────────────

TRACK = ".claude"
REGISTER_2 = """\
version: 2
roles:
  backlog:
    scope: shared
    file: tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  done:
    scope: shared
    file: tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
  arc-backlog:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  arc-done:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
CONFIG_2 = """\
version: 1
steps:
  - kind: open_tasks
    role: backlog
    title: "-- shared tasks --"
    line: "{count} open in the shared backlog"
    fallback: "(no shared backlog)"
  - kind: open_tasks
    role: arc-backlog
    title: "-- arc tasks --"
    line: "{count} open in this arc ({key})"
    fallback: "(this arc has no task block)"
"""
SHARED_TASKS = "# Tasks\n\n" + block("backlog", "- [ ] T-1 open", "- [ ] T-2 open", "- [x] T-3 done")
ALPHA_TASKS = "# alpha\n\n" + block("backlog", "- [ ] ZA-1", "- [ ] ZA-2", "- [ ] ZA-3", prefix="arc")
SHARED_LINES = ["-- shared tasks --", "2 open in the shared backlog"]


def _record(branch: str, key: str = "ZA") -> str:
    return f"key: {key}\nstatus: open\nbranch: {branch}\ncreated: 2026-12-01\n"


def _schema_2_tracking(root: Path) -> None:
    _put(root / TRACK / "handoff" / "registry.yaml", REGISTER_2)
    _put(root / TRACK / "resume.yaml", CONFIG_2)
    _put(root / TRACK / "tasks.md", SHARED_TASKS)


@pytest.fixture
def project(tmp_path) -> Path:
    """Folders, no repository: arc `alpha` has a task file, arc `beta` has none (AB-D21 (5): an arc
    may have none — `st-arc start` creates it, an adopted arc may predate it)."""
    root = tmp_path / "proj"
    _schema_2_tracking(root)
    _put(root / TRACK / "arcs" / "alpha" / "arc.yaml", _record("alpha"))
    _put(root / TRACK / "arcs" / "alpha" / "tasks.md", ALPHA_TASKS)
    _put(root / TRACK / "arcs" / "beta" / "arc.yaml", _record("beta", "ZB"))
    return root


def _resume(root: Path, *argv: str, capsys):
    rc = cli.main(["--repo-root", str(root), *argv])
    out = capsys.readouterr()
    return rc, out.out.splitlines(), out.err


def test_with_no_arc_named_an_arcs_count_is_skipped_whole(project, capsys):
    """No title and no fallback: there is no arc whose block could be missing."""
    assert _resume(project, capsys=capsys) == (0, SHARED_LINES, "")


def test_an_arcs_summary_counts_the_shared_file_and_the_named_arcs_own(project, capsys):
    rc, lines, err = _resume(project, "alpha", capsys=capsys)

    assert (rc, err) == (0, "")
    assert lines[1:] == SHARED_LINES + ["-- arc tasks --", "3 open in this arc (backlog)"]


def test_an_arc_with_no_task_file_prints_the_fallback(project, capsys):
    """Not a wrong path in the register, as a missing SHARED file is: the summary goes on."""
    rc, lines, err = _resume(project, "beta", capsys=capsys)

    assert (rc, err) == (0, "")
    assert lines[1:] == SHARED_LINES + ["-- arc tasks --", "(this arc has no task block)"]


def test_an_arcs_block_is_found_under_the_arc_prefix_only(project, capsys):
    """AB-D16: the marker prefix follows the role's scope — a `ref:` block in an arc's file is not
    the arc role's block."""
    _put(project / TRACK / "arcs" / "alpha" / "tasks.md", ALPHA_TASKS.replace("arc:backlog", "ref:backlog"))

    assert _resume(project, "alpha", capsys=capsys)[1][-2:] == ["-- arc tasks --", "(this arc has no task block)"]


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _new_repo(repo: Path) -> Path:
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    return repo


def _commit(repo: Path, message: str, *paths: str) -> None:
    _git(repo, "add", "--", *paths)
    _git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def arc_on_its_branch(tmp_path) -> Path:
    """A checkout on `main` that does not hold arc `alpha`: the arc's folder is on branch `alpha`."""
    repo = _new_repo(tmp_path / "repo")
    _schema_2_tracking(repo)
    _commit(repo, "tracking", TRACK)
    _git(repo, "checkout", "-q", "-b", "alpha")
    _put(repo / TRACK / "arcs" / "alpha" / "arc.yaml", _record("alpha"))
    _put(repo / TRACK / "arcs" / "alpha" / "tasks.md", ALPHA_TASKS)
    _commit(repo, "arc alpha", TRACK)
    _git(repo, "checkout", "-q", "main")
    return repo


@needs_git
def test_an_arc_read_from_its_branch_has_its_tasks_counted_there(arc_on_its_branch, capsys):
    rc, lines, err = _resume(arc_on_its_branch, "alpha", capsys=capsys)

    assert (rc, err) == (0, "")
    assert not (arc_on_its_branch / TRACK / "arcs").exists()  # the control: nothing of the arc is here
    assert any("read from refs/heads/alpha" in line for line in lines)
    assert lines[-4:] == SHARED_LINES + ["-- arc tasks --", "3 open in this arc (backlog)"]


@needs_git
def test_the_shared_count_is_this_checkouts_own_when_the_arc_is_read_from_its_branch(arc_on_its_branch, capsys):
    """Shared regions are this checkout's, always (step 2.1 slice B): the arc's branch holds the
    shared file too, as it was when the branch left."""
    _put(arc_on_its_branch / TRACK / "tasks.md",
         "# Tasks\n\n" + block("backlog", "- [ ] T-1 open", "- [ ] T-2 open", "- [ ] T-7 filed on main"))

    lines = _resume(arc_on_its_branch, "alpha", capsys=capsys)[1]

    assert lines[-4:-2] == ["-- shared tasks --", "3 open in the shared backlog"]


@needs_git
def test_an_arc_on_its_branch_with_no_task_file_prints_the_fallback(arc_on_its_branch, capsys):
    _git(arc_on_its_branch, "checkout", "-q", "alpha")
    _git(arc_on_its_branch, "rm", "-q", f"{TRACK}/arcs/alpha/tasks.md")
    _git(arc_on_its_branch, "commit", "-q", "-m", "no task file")
    _git(arc_on_its_branch, "checkout", "-q", "main")

    rc, lines, err = _resume(arc_on_its_branch, "alpha", capsys=capsys)

    assert (rc, err) == (0, "")
    assert lines[-2:] == ["-- arc tasks --", "(this arc has no task block)"]


# ── ref_keys: the ref blocks of tracked markdown ─────────────────────────────────────────────

KEYS = Step(kind="ref_keys", line="  {count} ref keys available", fallback="(not a git repository)")


@pytest.fixture
def docs(tmp_path) -> Path:
    """A repository whose tracked markdown holds TWO ref blocks — `alpha` (in two files) and `beta`
    — beside everything that is not one: a marker inside a sentence, a marker in a tracked file
    that is not markdown, and a block in a markdown file git does not track."""
    repo = _new_repo(tmp_path / "docs-repo")
    _put(repo / "README.md", "# Doc\n\n" + block("alpha", "a") + "\nsee " + ref("quoted") + " for the form\n")
    _put(repo / "docs" / "deep" / "guide.md", block("beta", "b") + "\n" + block("alpha", "again"))
    _put(repo / "tool.py", "MARKER = 1\n" + ref("in-code") + "\n")
    _commit(repo, "docs", "README.md", "docs", "tool.py")
    _put(repo / "scratch.md", block("untracked", "u"))
    return repo


def _keys(repo: Path) -> list:
    return render(KEYS, Context(repo, {}, date="2026-12-08"))


@needs_git
def test_the_ref_blocks_of_tracked_markdown_are_counted_once_each(docs):
    assert _keys(docs) == ["  2 ref keys available"]


@needs_git
def test_a_block_added_to_a_tracked_file_counts_before_it_is_committed(docs):
    """The working tree's text, as `ref-lookup.sh` reads it — the files are git's, the bytes are not."""
    with (docs / "README.md").open("a", encoding="utf-8") as readme:
        readme.write("\n" + block("gamma", "g"))

    assert _keys(docs) == ["  3 ref keys available"]


@needs_git
def test_a_file_with_windows_line_ends_is_counted(docs):
    """ARC-D17: `git grep` hands back the line with its carriage return."""
    (docs / "docs" / "deep" / "guide.md").write_bytes(block("beta", "b").replace("\n", "\r\n").encode("utf-8"))

    assert _keys(docs) == ["  2 ref keys available"]


@needs_git
def test_a_repository_with_no_ref_block_prints_zero(tmp_path):
    repo = _new_repo(tmp_path / "bare-docs")
    _put(repo / "README.md", "# Doc\n\njust prose\n")
    _commit(repo, "docs", "README.md")

    assert _keys(repo) == ["  0 ref keys available"]


@needs_git
def test_a_folder_that_is_no_repository_prints_the_fallback(tmp_path):
    """It ran and could not ask: not the same as a repository with no block."""
    folder = tmp_path / "plain"
    _put(folder / "README.md", block("alpha", "a"))

    assert _keys(folder) == ["(not a git repository)"]


@needs_git
def test_the_tracked_files_are_searched_in_one_git_process(docs, monkeypatch):
    """The bash step cost about 3 s in llm; this one must not grow with the number of files."""
    real, seen = subprocess.run, []

    def counting(command, *args, **kwargs):
        seen.append(list(command))
        return real(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", counting)

    assert _keys(docs) == ["  2 ref keys available"]
    assert [(command[0], "grep" in command) for command in seen] == [("git", True)]   # ONE process, the grep
