# test_register_schema.py — register schema 2 (session-arcs step 1.2; ARC-D6, ARC-D9).
#
# Pins: schema 1 loads unchanged and now carries its version; schema 2 is PARSED by the package but
# RUN only by callers that opt in — the default refuses it before any consumer joins a path (fail
# closed: a consumer not yet taught v2 must not read a v2 path against the project root); v2's
# path and placeholder rules, written as the hand-edited YAML they guard against; `instantiate`;
# and both CLIs refusing a v2 register with nothing read from the wrong root and nothing written.

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from sessiontracking.register.registry_io import RegistryError, load_register
from sessiontracking.register.schema import (
    SUPPORTED_REGISTER_SCHEMAS, Register, instantiate,
)

REAL_REGISTRY = Path(__file__).parent.parent / "files" / "registry.yaml"
V2 = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
    used_by: [read, write]
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
    used_by: [read, write]
"""
BOTH = (1, 2)


def _write(tmp_path: Path, text: str, name: str = "registry.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _one_role(scope: str, file: str) -> str:
    """A v2 register with one role whose `scope:` and `file:` are written VERBATIM into the YAML."""
    return f"version: 2\nroles:\n  r:\n    scope: {scope}\n    file: {file}\n"


# ---- schema 1 is unchanged, and says so ------------------------------------------------------

def test_a_v1_register_carries_its_version(tmp_path):
    register = load_register(_write(tmp_path, "version: 1\nroles:\n  a:\n    file: x.md\n"))
    assert register == {"a": {"file": "x.md"}} and register.version == 1


def test_an_unversioned_register_is_schema_1(tmp_path):
    assert load_register(_write(tmp_path, "roles:\n  a:\n    file: x.md\n")).version == 1


def test_the_real_register_is_schema_1_and_loads_as_its_raw_roles():
    raw = yaml.safe_load(REAL_REGISTRY.read_text(encoding="utf-8"))["roles"]
    register = load_register(REAL_REGISTRY)
    assert register.version == 1 and dict(register) == raw


def test_a_v1_register_loads_when_the_caller_also_runs_v2(tmp_path):
    register = load_register(_write(tmp_path, "version: 1\nroles:\n  a:\n    file: x.md\n"), schemas=BOTH)
    assert register.version == 1


@pytest.mark.parametrize("raw", ["true", "2.0", "'1'", "1.0"], ids=["bool", "float-2", "string", "float-1"])
def test_a_version_that_is_not_an_integer_is_refused(tmp_path, raw):
    """`True == 1` and `2.0 in (1, 2)` are both true in Python: an `in` check alone accepts these."""
    with pytest.raises(RegistryError, match="integer"):
        load_register(_write(tmp_path, f"version: {raw}\nroles:\n  a:\n    file: x.md\n"), schemas=BOTH)


def test_both_schemas_are_known():
    assert SUPPORTED_REGISTER_SCHEMAS == (1, 2)


# ---- schema 2 fails closed: only a caller that opts in runs it --------------------------------

def test_a_v2_register_is_refused_by_default(tmp_path):
    with pytest.raises(RegistryError) as refused:
        load_register(_write(tmp_path, V2))
    message = str(refused.value)
    assert "schema 2" in message and "runs schema 1 only" in message


def test_the_v2_refusal_is_not_the_unknown_schema_refusal(tmp_path):
    """Two different facts: a schema this package does not know (upgrade the package) and one it
    knows but this command does not run yet (nothing to upgrade)."""
    with pytest.raises(RegistryError) as gate:
        load_register(_write(tmp_path, V2))
    with pytest.raises(RegistryError) as unknown:
        load_register(_write(tmp_path, "version: 99\nroles: {}\n", "r99.yaml"))
    assert "understands" not in str(gate.value)
    assert "understands" in str(unknown.value)


def test_a_v2_register_loads_when_the_caller_opts_in(tmp_path):
    register = load_register(_write(tmp_path, V2), schemas=BOTH)
    assert register.version == 2
    assert register["arc-status"]["file"] == "arcs/{arc}/context.md"


def test_a_caller_cannot_opt_into_a_schema_the_package_does_not_know(tmp_path):
    with pytest.raises(ValueError):
        load_register(_write(tmp_path, V2), schemas=(1, 2, 3))


# ---- schema 2's rules, as hand-edited YAML -----------------------------------------------------

@pytest.mark.parametrize("scope, file", [
    ("shared", "context.md"),
    ("shared", "config/notes.md"),
    ("arc", "arcs/{arc}/context.md"),
    # Until step 1.6 these two also loaded: `'{arc}/context.md'` (no parent folder) and
    # `'arcs/{arc}/sessions/index.md'` (inside the entries folder). The layout refuses both —
    # tests/test_register_layout.py.
    ("arc", "'arcs/{arc}/notes/index.md'"),
])
def test_a_well_formed_v2_role_loads(tmp_path, scope, file):
    load_register(_write(tmp_path, _one_role(scope, file)), schemas=BOTH)


@pytest.mark.parametrize("scope", ["''", "~", "3", "yes", "Shared", "both", "[shared]"],
                         ids=["empty", "null", "number", "yes-is-bool", "capitalised", "unknown", "list"])
def test_a_bad_scope_is_refused(tmp_path, scope):
    with pytest.raises(RegistryError, match=r"'r'.*scope must be one of"):
        load_register(_write(tmp_path, _one_role(scope, "context.md")), schemas=BOTH)


def test_a_missing_scope_is_refused(tmp_path):
    text = "version: 2\nroles:\n  r:\n    file: context.md\n"
    with pytest.raises(RegistryError, match=r"'r'.*scope must be one of"):
        load_register(_write(tmp_path, text), schemas=BOTH)


@pytest.mark.parametrize("file", ["''", "~", "3", "[a.md]"], ids=["empty", "null", "number", "list"])
def test_a_file_that_is_not_a_path_is_refused(tmp_path, file):
    with pytest.raises(RegistryError, match=r"'r'.*file"):
        load_register(_write(tmp_path, _one_role("shared", file)), schemas=BOTH)


@pytest.mark.parametrize("role", ["~", "[a, b]", "context.md"], ids=["null", "list", "string"])
def test_a_role_that_is_not_a_mapping_is_refused(tmp_path, role):
    with pytest.raises(RegistryError, match=r"'r'"):
        load_register(_write(tmp_path, f"version: 2\nroles:\n  r: {role}\n"), schemas=BOTH)


@pytest.mark.parametrize("file", [
    pytest.param("/abs/context.md", id="posix-absolute"),
    pytest.param("'C:/x/context.md'", id="windows-drive"),      # relative on POSIX, absolute on Windows
    pytest.param("'C:context.md'", id="windows-drive-relative"),
    pytest.param("'a\\b.md'", id="backslash"),
    pytest.param("'//server/share/x.md'", id="unc-like"),
    pytest.param("../context.md", id="dotdot-first"),
    pytest.param("a/../../context.md", id="dotdot-inside"),
    pytest.param("./context.md", id="dot"),
    pytest.param("a//b.md", id="empty-segment"),
    pytest.param("a/", id="trailing-slash"),
])
def test_a_file_that_could_leave_the_tracking_root_is_refused(tmp_path, file):
    with pytest.raises(RegistryError, match=r"'r'.*file"):
        load_register(_write(tmp_path, _one_role("shared", file)), schemas=BOTH)


@pytest.mark.parametrize("file", [
    pytest.param("arcs/context.md", id="no-placeholder"),
    pytest.param("'arcs/{arc}/{arc}.md'", id="placeholder-plus-suffix"),
    pytest.param("'arcs/{arc}/x/{arc}/c.md'", id="two-placeholders"),
    pytest.param("'arcs/x{arc}/c.md'", id="part-of-a-segment"),
    pytest.param("'arcs/{arc!r}/c.md'", id="format-conversion"),
    pytest.param("'arcs/{arc.x}/c.md'", id="format-attribute"),
    pytest.param("'arcs/{}/c.md'", id="empty-braces"),
    pytest.param("'arcs/{{arc}}/c.md'", id="doubled-braces"),
    pytest.param("'arcs/{ARC}/c.md'", id="wrong-case"),
    pytest.param("'arcs/{name}/c.md'", id="other-placeholder"),
])
def test_an_arc_role_needs_exactly_one_whole_arc_segment(tmp_path, file):
    with pytest.raises(RegistryError, match=r"'r'.*file"):
        load_register(_write(tmp_path, _one_role("arc", file)), schemas=BOTH)


# Not `arcs/{arc}/…`: since step 1.6 a shared file inside the arcs folder is refused for THAT, so
# the placeholder rule would no longer be what this case tests.
@pytest.mark.parametrize("file", ["'notes/{arc}/context.md'", "'notes}.md'", "'{x}.md'"],
                         ids=["arc-placeholder", "stray-brace", "other-placeholder"])
def test_a_shared_role_has_no_placeholder(tmp_path, file):
    with pytest.raises(RegistryError, match=r"'r'.*file"):
        load_register(_write(tmp_path, _one_role("shared", file)), schemas=BOTH)


def test_every_v2_refusal_names_the_file(tmp_path):
    path = _write(tmp_path, _one_role("both", "context.md"))
    with pytest.raises(RegistryError) as refused:
        load_register(path, schemas=BOTH)
    assert str(refused.value).startswith(f"{path}: ")


# ---- instantiate: one arc's register -----------------------------------------------------------

def _v2(tmp_path) -> Register:
    return load_register(_write(tmp_path, V2), schemas=BOTH)


def test_instantiate_fills_arc_roles_and_leaves_shared_ones(tmp_path):
    register = instantiate(_v2(tmp_path), "oficina-p3")
    assert register["arc-status"]["file"] == "arcs/oficina-p3/context.md"
    assert register["current-status"]["file"] == "context.md"


def test_instantiate_keeps_the_version_and_the_type(tmp_path):
    register = instantiate(_v2(tmp_path), "oficina-p3")
    assert type(register) is Register and register.version == 2


def test_instantiate_does_not_touch_its_input(tmp_path):
    original = _v2(tmp_path)
    instantiate(original, "oficina-p3")
    assert original["arc-status"]["file"] == "arcs/{arc}/context.md"


@pytest.mark.parametrize("arc", [
    pytest.param("", id="empty"),
    pytest.param(" p3", id="leading-space"),
    pytest.param("p3 ", id="trailing-space"),
    pytest.param("a/b", id="slash"),
    pytest.param("a\\b", id="backslash"),
    pytest.param(".", id="dot"),
    pytest.param("..", id="dotdot"),
    pytest.param("{arc}", id="placeholder"),
    pytest.param("c:x", id="colon"),
    pytest.param("p3\n", id="newline"),
    pytest.param("p\x003", id="nul"),
    pytest.param(None, id="none"),
    pytest.param(3, id="int"),
])
def test_instantiate_refuses_a_name_that_is_not_one_folder(tmp_path, arc):
    with pytest.raises(RegistryError, match="arc"):
        instantiate(_v2(tmp_path), arc)


def test_instantiate_refuses_a_v1_register():
    with pytest.raises(RegistryError, match="schema 2"):
        instantiate(load_register(REAL_REGISTRY), "oficina-p3")


# ---- Register is a dict: what does NOT carry the version ---------------------------------------

def test_a_plain_copy_drops_the_version(tmp_path):
    """Documented hazard: dict(r) and r.copy() return plain dicts. Pass the Register itself."""
    register = _v2(tmp_path)
    assert not hasattr(dict(register), "version")
    assert not hasattr(register.copy(), "version")


# ---- both CLIs refuse a v2 register: nothing read from the wrong root, nothing written ---------

PLANTED = "PLANTED-AT-THE-PROJECT-ROOT"


def _project_with_a_planted_context(tmp_path) -> Path:
    """A project whose ROOT holds `context.md` — the file a v2 `file: context.md` names relative to
    the TRACKING root. A consumer that joined it to the project root would read this one."""
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "master"], cwd=project, check=True)
    (project / "context.md").write_text(
        f"<!-- ref:current-status -->\n{PLANTED}\n<!-- /ref:current-status -->\n", encoding="utf-8")
    return project


def _resume(project: Path, tmp_path: Path):
    from sessiontracking.resume import cli
    config = _write(tmp_path, "steps:\n  - kind: region\n    role: current-status\n", "resume.yaml")
    registry = _write(tmp_path, V2)
    return cli, ["--repo-root", str(project), "--registry", str(registry), "--config", str(config),
                 "--date", "2026-12-03"]


AT_THE_TRACKING_ROOT = "READ-FROM-THE-TRACKING-ROOT"


def _with_a_tracking_context(project: Path) -> Path:
    tracked = project / ".claude" / "context.md"
    tracked.parent.mkdir()
    tracked.write_text(
        f"<!-- ref:current-status -->\n{AT_THE_TRACKING_ROOT}\n<!-- /ref:current-status -->\n", encoding="utf-8")
    return project


def test_st_resume_runs_a_v2_register_since_step_2_1_and_reads_the_tracking_root(tmp_path, capsys):
    """Until step 2.1 the summary refused a v2 register ("schema 2"), by the fail-closed gate.
    Inverted, not deleted: it runs one now, and what the gate guarded against still must not happen —
    a v2 `file: context.md` is read under the TRACKING root, never the project's file of that name."""
    project = _with_a_tracking_context(_project_with_a_planted_context(tmp_path))
    cli, argv = _resume(project, tmp_path)
    assert cli.main(argv) == 0
    out, err = capsys.readouterr()
    assert (out, err) == (f"{AT_THE_TRACKING_ROOT}\n", "")


def test_the_fixture_is_dangerous_when_files_hang_off_the_project_root(tmp_path, capsys, monkeypatch):
    """The negative control: join a v2 `file:` to the PROJECT root, and resume prints the planted
    file. If this ever stops printing PLANTED, the test above proves nothing."""
    project = _with_a_tracking_context(_project_with_a_planted_context(tmp_path))
    cli, argv = _resume(project, tmp_path)
    monkeypatch.setattr(cli, "register_root", lambda roots, register: roots.project)
    assert cli.main(argv) == 0
    assert PLANTED in capsys.readouterr().out


def _snapshot(root: Path) -> dict:
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts}


def test_st_handoff_runs_a_v2_register_since_step_1_6_and_this_payload_is_what_it_refuses(tmp_path, capsys):
    """Until step 1.6 the REGISTER was refused here ("schema 2"), by the fail-closed gate. The
    handoff now runs schema 2 (tests/test_handoff_v2.py), so it gets as far as the payload — which
    has no frontmatter — and still writes nothing."""
    from sessiontracking.handoff import cli
    project = _project_with_a_planted_context(tmp_path)
    registry = _write(tmp_path, V2)
    payload = _write(tmp_path, "## Session title\nx\n", "payload.md")
    before = _snapshot(project)
    assert cli.main(["--payload", str(payload), "--repo-root", str(project),
                     "--registry", str(registry)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "validation_failed" and "frontmatter" in result["reason"]
    assert _snapshot(project) == before
    assert payload.exists()
