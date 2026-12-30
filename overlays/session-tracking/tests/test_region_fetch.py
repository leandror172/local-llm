"""`st-resume --region <role> [--arc NAME]` — fetch with hash (session-arcs step 1.4; ARC-D12, ARC-D17).

The command prints ONE region: line 1 is `base: <hash>`, and everything after it is the region's
interior, byte for byte. The base is what the stale-base check (step 1.5) compares, so it covers the
region and nothing else. This is also the FIRST consumer of register schema 2: a schema-2 `file:`
is joined to the TRACKING root, a schema-1 `file:` to the PROJECT root.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
Expected hashes are computed with hashlib here, never through the function under test.
"""

import hashlib
import subprocess
from pathlib import Path

import pytest

from sessiontracking.register.locator import Region, region_base
from sessiontracking.resume import cli
from sessiontracking.roots import ENV_VAR

V1 = """\
version: 1
roles:
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  active-decisions:
    file: .claude/session-context.md
    locator: {type: ref_block, key: active-decisions}
    write_mode: replace
  header-current-session:
    file: .claude/session-context.md
    locator: {type: field, label: Current Session}
    write_mode: nomodel
  log-entry:
    file: .claude/session-log.md
    locator: {type: structural, pattern: "^---$", occurrence: 1, position: after}
    write_mode: prepend
  tasks-checkoff:
    file: .claude/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""

V2 = """\
version: 2
roles:
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
  active-decisions:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: active-decisions}
    write_mode: replace
"""


def _expected_base(interior: str) -> str:
    return hashlib.sha256(interior.encode("utf-8")).hexdigest()[:16]


def _block(prefix: str, key: str, interior: str) -> str:
    return f"<!-- {prefix}:{key} -->\n{interior}<!-- /{prefix}:{key} -->\n"


def _put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _v1_project(tmp_path: Path, status="STATUS\nline 2\n", decisions="DECISIONS\n") -> Path:
    project = tmp_path / "project"
    _put(project / ".claude/handoff/registry.yaml", V1)
    _put(project / ".claude/session-context.md",
         "# Context\n**Current Session:** 144\n\n"
         + _block("ref", "current-status", status) + "between\n"
         + _block("ref", "active-decisions", decisions))
    return project


def _v2_tracking(root: Path) -> Path:
    """A schema-2 tracking folder: a shared file and two arcs with the SAME key in each."""
    _put(root / "handoff/registry.yaml", V2)
    _put(root / "context.md", _block("ref", "active-decisions", "SHARED DECISIONS\n"))
    _put(root / "arcs/P3/context.md", "# P3\n" + _block("arc", "status", "P3 STATUS\n"))
    _put(root / "arcs/handoff/context.md", "# handoff\n" + _block("arc", "status", "HANDOFF STATUS\n"))
    return root


def _fetch(capsys, project: Path, *args: str):
    rc = cli.main(["--repo-root", str(project), *args])
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _refused(capsys, project: Path, *args: str) -> str:
    """The message of a refusal: exit 2, NOTHING on stdout."""
    rc, out, err = _fetch(capsys, project, *args)
    assert (rc, out) == (2, "")
    assert err.startswith("st-resume: ")
    return err


# ---- the wire format --------------------------------------------------------------------------

def test_a_region_is_printed_as_a_base_line_then_its_interior_byte_for_byte(tmp_path, capsys):
    project = _v1_project(tmp_path)
    rc, out, err = _fetch(capsys, project, "--region", "current-status")
    assert (rc, err) == (0, "")
    interior = "STATUS\nline 2\n"
    assert out == f"base: {_expected_base(interior)}\n{interior}"


def test_a_field_role_prints_its_value(tmp_path, capsys):
    project = _v1_project(tmp_path)
    rc, out, _ = _fetch(capsys, project, "--region", "header-current-session")
    assert rc == 0
    assert out == f"base: {_expected_base('144')}\n144"


def test_an_empty_block_has_a_base_of_its_own(tmp_path, capsys):
    """Empty is a state a later writer can make stale — it is not 'nothing to fetch'."""
    project = _v1_project(tmp_path, status="")
    rc, out, _ = _fetch(capsys, project, "--region", "current-status")
    assert rc == 0
    assert out == f"base: {hashlib.sha256(b'').hexdigest()[:16]}\n"


def test_the_fetch_needs_no_resume_config(tmp_path, capsys):
    """It reads the register the handoff writes through — never resume.yaml, which could name
    another one (`registry:`) and so hand out a base the handoff cannot reproduce."""
    project = _v1_project(tmp_path)
    assert not (project / ".claude/resume.yaml").exists()
    assert _fetch(capsys, project, "--region", "current-status")[0] == 0
    _put(project / ".claude/resume.yaml", "steps: [\n")  # unparseable: proof it is not read
    assert _fetch(capsys, project, "--region", "current-status")[0] == 0


# ---- what the base covers ---------------------------------------------------------------------

def test_the_base_is_the_sha256_of_the_interior_cut_to_16_hex():
    region = Region(kind="ref_block", mode="replace", start=0, end=4, interior="é→\n")
    assert region_base(region) == hashlib.sha256("é→\n".encode("utf-8")).hexdigest()[:16]
    assert len(region_base(region)) == 16


def test_the_base_follows_the_region_and_nothing_else(tmp_path, capsys):
    project = _v1_project(tmp_path)
    context = project / ".claude/session-context.md"
    before = _fetch(capsys, project, "--region", "current-status")[1].splitlines()[0]

    text = context.read_text(encoding="utf-8")
    _put(context, text.replace("DECISIONS\n", "DECISIONS, edited by another session\n")
                      .replace("# Context", "# Context (retitled)"))
    assert _fetch(capsys, project, "--region", "current-status")[1].splitlines()[0] == before

    _put(context, context.read_text(encoding="utf-8").replace("STATUS\n", "STATUS, edited\n"))
    assert _fetch(capsys, project, "--region", "current-status")[1].splitlines()[0] != before


def test_crlf_on_disk_gives_the_base_of_the_lf_text(tmp_path, capsys):
    """Every read goes through fileio (universal newlines), and so will the handoff's: the base must
    not depend on how a checkout or a sync client spelled the line ends."""
    project = _v1_project(tmp_path)
    context = project / ".claude/session-context.md"
    rc, lf_out, _ = _fetch(capsys, project, "--region", "current-status")
    assert rc == 0 and lf_out.endswith("STATUS\nline 2\n")  # or two failures would compare equal
    context.write_bytes(context.read_bytes().replace(b"\n", b"\r\n"))
    assert b"\r\n" in context.read_bytes()
    assert _fetch(capsys, project, "--region", "current-status")[1] == lf_out


# ---- which root a register's file: is joined to -----------------------------------------------

def test_a_schema_1_file_is_joined_to_the_project_root(tmp_path, capsys):
    """The decoy sits where a TRACKING-root join would look: <project>/.claude/.claude/…"""
    project = _v1_project(tmp_path)
    _put(project / ".claude/.claude/session-context.md",
         _block("ref", "current-status", "DECOY under the tracking root\n"))
    out = _fetch(capsys, project, "--region", "current-status")[1]
    assert out.endswith("STATUS\nline 2\n")


def test_a_schema_2_file_is_joined_to_the_tracking_root_at_the_default_root(tmp_path, capsys):
    """The decoy sits where a PROJECT-root join would look: <project>/context.md"""
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    _put(project / "context.md", _block("ref", "active-decisions", "DECOY in the project\n"))
    rc, out, _ = _fetch(capsys, project, "--region", "active-decisions")
    assert rc == 0
    interior = "SHARED DECISIONS\n"
    assert out == f"base: {_expected_base(interior)}\n{interior}"


def test_a_plain_folder_named_by_the_environment_is_refused_by_the_fetch_as_no_tracking_store(
        tmp_path, capsys, monkeypatch):
    """Inverted at step 3.2, not deleted (user ruling 2026-12-11): this scenario used to print the region.
    `--region` now asks the store first, and a plain folder with no git is no tracking store — refused in
    the store check's own words, exit 2, nothing on stdout. What this test used to prove (the root the
    environment names is the root `--region` reads) is now a positive story against a REAL store in
    tests/test_resume_store_check.py."""
    project = tmp_path / "project"
    _put(project / "context.md", _block("ref", "active-decisions", "DECOY in the project\n"))
    _put(project / ".claude/context.md", _block("ref", "active-decisions", "DECOY in .claude\n"))
    tracking_root = _v2_tracking(tmp_path / "One Drive" / "tracking")
    monkeypatch.setenv(ENV_VAR, str(tracking_root))
    message = _refused(capsys, project, "--region", "active-decisions")
    assert "cannot be used: it is a non-empty folder that is no tracking store." in message
    assert str(tracking_root) in message and f"(${ENV_VAR})" in message
    assert "SHARED DECISIONS" not in message and "File not found" not in message


def test_a_plain_folder_named_by_git_config_is_refused_by_the_fetch_as_no_tracking_store(tmp_path, capsys):
    """Inverted at step 3.2, not deleted (user ruling 2026-12-11): this scenario used to print the region.
    `--region` now asks the store first, and a plain folder with no git is no tracking store — refused in
    the store check's own words, exit 2, nothing on stdout. What this test used to prove (the root the
    git config names is the root `--region` reads) is now a positive story against a REAL store in
    tests/test_resume_store_check.py."""
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    tracking_root = _v2_tracking(tmp_path / "external")
    subprocess.run(["git", "-C", str(project), "config", "--local", "sessiontracking.root", str(tracking_root)],
                   check=True)
    message = _refused(capsys, project, "--region", "active-decisions")
    assert "cannot be used: it is a non-empty folder that is no tracking store." in message
    assert str(tracking_root) in message and "(git config sessiontracking.root)" in message
    assert "SHARED DECISIONS" not in message and "File not found" not in message


# ---- AB-D10, now by schema: a non-default root is refused under schema 1 ONLY ------------------

def test_a_schema_1_register_at_a_non_default_root_is_refused(tmp_path, capsys, monkeypatch):
    """No --registry: the register is found AT the configured root — a tracking folder someone moved
    and pointed the root at. That is the case AB-D10 is about. Its control is the next test."""
    project = _v1_project(tmp_path)
    moved = tmp_path / "moved"
    (project / ".claude").rename(moved)
    monkeypatch.setenv(ENV_VAR, str(moved))
    message = _refused(capsys, project, "--region", "current-status")
    assert "schema 1" in message
    assert str(moved) in message and str(project / ".claude") in message


def test_the_same_folder_is_fetched_from_when_it_is_the_default_root(tmp_path, capsys):
    project = _v1_project(tmp_path)
    assert _fetch(capsys, project, "--region", "current-status")[0] == 0


def test_rendering_a_schema_1_register_at_a_non_default_root_is_refused_without_registry_flags(
        tmp_path, capsys, monkeypatch):
    """The render path's guard, reached the way a user reaches it: both files found at the root."""
    project = _v1_project(tmp_path)
    _put(project / ".claude/resume.yaml", "version: 1\nsteps:\n  - kind: text\n    lines: [RENDERED]\n")
    assert _fetch(capsys, project) == (0, "RENDERED\n", "")
    moved = tmp_path / "moved"
    (project / ".claude").rename(moved)
    monkeypatch.setenv(ENV_VAR, str(moved))
    assert "schema 1" in _refused(capsys, project)


def test_rendering_runs_a_schema_2_register_since_step_2_1(tmp_path, capsys):
    """Until step 2.1 only --region ran schema 2 and the summary refused it ("runs schema 1 only").
    Inverted, not deleted: the summary renders now (tests/test_resume_arc.py), and the fetch beside
    it still answers."""
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    _put(project / ".claude/resume.yaml", "version: 1\nsteps:\n  - kind: text\n    lines: [RENDERED]\n")
    assert _fetch(capsys, project) == (0, "RENDERED\n", "")
    assert _fetch(capsys, project, "--region", "active-decisions")[0] == 0


# ---- arcs -------------------------------------------------------------------------------------

@pytest.mark.parametrize("arc, interior", [("P3", "P3 STATUS\n"), ("handoff", "HANDOFF STATUS\n")],
                         ids=["P3", "handoff"])
def test_an_arc_role_is_fetched_from_the_named_arc(tmp_path, capsys, arc, interior):
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    rc, out, _ = _fetch(capsys, project, "--region", "arc-status", "--arc", arc)
    assert rc == 0
    assert out == f"base: {_expected_base(interior)}\n{interior}"


def test_an_arc_role_without_an_arc_says_to_pass_one(tmp_path, capsys):
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    message = _refused(capsys, project, "--region", "arc-status")
    assert "pass --arc" in message
    assert "arc-status" in message
    assert "{arc}" not in message  # not a missing-file message about an unfilled template


def test_a_shared_role_may_be_fetched_with_an_arc_named(tmp_path, capsys):
    """An arc session passes --arc on every fetch; a shared role has one file whatever the arc."""
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    plain = _fetch(capsys, project, "--region", "active-decisions")
    assert plain[0] == 0
    assert _fetch(capsys, project, "--region", "active-decisions", "--arc", "P3") == plain


@pytest.mark.parametrize("name", ["../P3", "P3/sessions", "", ".", "{arc}", " P3"],
                         ids=["dotdot", "nested", "empty", "dot", "template", "leading-space"])
def test_an_arc_name_that_is_not_one_folder_is_refused(tmp_path, capsys, name):
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    assert "must be one folder name" in _refused(capsys, project, "--region", "arc-status", "--arc", name)


def test_an_arc_whose_file_is_missing_names_the_file(tmp_path, capsys):
    project = tmp_path / "project"
    _v2_tracking(project / ".claude")
    message = _refused(capsys, project, "--region", "arc-status", "--arc", "nope")
    assert str(project / ".claude" / "arcs" / "nope" / "context.md") in message


def test_naming_an_arc_under_a_schema_1_register_is_refused(tmp_path, capsys):
    project = _v1_project(tmp_path)
    message = _refused(capsys, project, "--region", "current-status", "--arc", "P3")
    assert "arcs need register schema 2" in message


def test_an_arc_named_for_the_summary_of_a_schema_1_register_is_refused(tmp_path, capsys):
    """Until step 2.1 `--arc` without `--region` was refused outright. The summary takes an arc now —
    under schema 2. Under schema 1 it is still refused, by the schema: otherwise `st-resume --arc P3`
    would render the whole-project summary and look arc-aware."""
    project = _v1_project(tmp_path)
    _put(project / ".claude/resume.yaml", "version: 1\nsteps:\n  - kind: text\n    lines: [RENDERED]\n")
    assert "arcs need register schema 2" in _refused(capsys, project, "--arc", "P3")


# ---- what cannot be fetched -------------------------------------------------------------------

def test_an_unknown_role_is_refused_and_the_roles_are_listed(tmp_path, capsys):
    project = _v1_project(tmp_path)
    message = _refused(capsys, project, "--region", "curent-status")
    assert "'curent-status'" in message
    assert "active-decisions, current-status, header-current-session" in message


@pytest.mark.parametrize("role, kind", [("log-entry", "structural"), ("tasks-checkoff", "checklist")])
def test_a_role_with_no_region_to_replace_is_refused_by_its_locator_type(tmp_path, capsys, role, kind):
    """A structural role is an insertion point and a checklist role needs a task id: neither has
    content a second session could overwrite. (An EMPTY block is not this case — see above.)"""
    project = _v1_project(tmp_path)
    _put(project / ".claude/session-log.md", "# Log\n\n---\n\n## 2026-12-05 - Session 144\n")
    _put(project / ".claude/tasks.md", "- [ ] (T-1) a task\n")
    message = _refused(capsys, project, "--region", role)
    assert kind in message and role in message


def test_an_absent_block_is_an_error_here(tmp_path, capsys):
    """The render path prints a fallback for an absent block. A fetch that printed an empty region
    with a base would invite a handoff to 'replace' a block that is not there."""
    project = _v1_project(tmp_path)
    context = project / ".claude/session-context.md"
    _put(context, context.read_text(encoding="utf-8").replace("<!-- /ref:current-status -->\n", ""))
    message = _refused(capsys, project, "--region", "current-status")
    assert "ref block <!-- ref:current-status --> not found" in message  # not ANY "not found"


def test_a_missing_file_is_refused_and_named(tmp_path, capsys):
    project = _v1_project(tmp_path)
    (project / ".claude/session-context.md").unlink()
    assert str(project / ".claude" / "session-context.md") in _refused(capsys, project, "--region", "current-status")


def test_a_missing_register_is_refused(tmp_path, capsys):
    # Reversed by step 4.2 (AB-D37 (5)): no register where the lookup looks and no setting is a project that is NOT
    # TRACKED, and the fetch says so — it said "File not found: <project>/.claude/handoff/registry.yaml". This folder
    # lies in no git work tree, which is then the cause named (4.2-10, mend 3; 4.2-12).
    project = tmp_path / "project"
    project.mkdir()
    message = _refused(capsys, project, "--region", "current-status")
    assert message == (
        f"st-resume: {project} is not tracked: it is in no git work tree, and tracking needs one — run the command in "
        f"a repository's work tree, or name one with `--repo-root`.\n")
