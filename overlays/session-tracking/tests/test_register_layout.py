"""The schema-2 register's `layout:` block (session-arcs step 1.6; ARC-D3, AB-D20 (5)).

    layout:
      arcs: arcs            # <root>/<arcs>/<name>/  — one folder per arc, holding its arc.yaml
      sessions: sessions    # <root>/<sessions>/ and <root>/<arcs>/<name>/<sessions>/ — the entries

Both keys are optional and default to ARC-D3's names. The block exists so the arc folder has ONE
spelling: the role templates must start with `<arcs>/{arc}/`, and the code derives `arc.yaml` and the
entry folders from the same two names. Before it, schema 2 accepted `work/{arc}/context.md` as a role
path while the handoff would have looked for `arcs/<name>/arc.yaml`.

It also fences what the handoff writes WHOLE — entry files, `LATEST`, `arc.yaml` — from the roles,
which edit regions: a role pointed at one of them is refused at load.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

from pathlib import Path

import pytest

from sessiontracking.register import (
    Layout, Register, RegistryError, arc_folder, arc_metadata_file, arc_sessions_folder, instantiate,
    load_register, shared_sessions_folder,
)

BOTH = (1, 2)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "registry.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _v2(layout: str = "", *, arc_file: str = "arcs/{arc}/context.md", shared_file: str = "context.md") -> str:
    """A schema-2 register; `layout` is written VERBATIM as the block's body (or omitted)."""
    block = f"layout:{layout}\n" if layout else ""
    return (f"version: 2\n{block}roles:\n"
            f"  arc-status:\n    scope: arc\n    file: '{arc_file}'\n"
            f"  current-status:\n    scope: shared\n    file: '{shared_file}'\n")


def _load(tmp_path, text: str) -> Register:
    return load_register(_write(tmp_path, text), schemas=BOTH)


def _refused(tmp_path, text: str) -> str:
    with pytest.raises(RegistryError) as refusal:
        _load(tmp_path, text)
    return str(refusal.value)


# ---- the block ---------------------------------------------------------------------------------

def test_without_the_block_the_layout_is_arc_d3s(tmp_path):
    assert _load(tmp_path, _v2()).layout == Layout(arcs="arcs", sessions="sessions")


def test_the_block_renames_both_folders(tmp_path):
    register = _load(tmp_path, _v2("\n  arcs: work\n  sessions: log", arc_file="work/{arc}/context.md"))
    assert register.layout == Layout(arcs="work", sessions="log")


def test_a_key_left_out_keeps_its_default(tmp_path):
    assert _load(tmp_path, _v2("\n  sessions: log")).layout == Layout(arcs="arcs", sessions="log")
    assert _load(tmp_path, _v2(" {}")).layout == Layout()


@pytest.mark.parametrize("body, names", [
    ("\n  arcs: on", "arcs"),
    ("\n  arcs: 3", "arcs"),
    ("\n  arcs: ''", "arcs"),
    ("\n  arcs: ~", "arcs"),
    ("\n  arcs: a/b", "arcs"),
    ("\n  arcs: 'a\\\\b'", "arcs"),
    ("\n  arcs: ..", "arcs"),
    ("\n  arcs: .", "arcs"),
    ("\n  arcs: '{arc}'", "arcs"),
    ("\n  arcs: ' x'", "arcs"),
    ("\n  arcs: 'C:x'", "arcs"),
    ("\n  sessions: [a]", "sessions"),
    ("\n  sessions: no", "sessions"),
], ids=["yaml-bool", "number", "empty", "null", "two-segments", "backslash", "parent", "here",
        "placeholder", "leading-space", "drive", "list", "no-is-bool"])
def test_a_layout_value_that_is_not_one_folder_name_is_refused(tmp_path, body, names):
    # "one folder name": without it this passed on the WRONG refusal — a bad `arcs:` value also
    # makes every arc role miss its prefix, and that message names layout.arcs too.
    message = _refused(tmp_path, _v2(body, arc_file="x/{arc}/c.md"))
    assert "layout" in message and names in message and "one folder name" in message


@pytest.mark.parametrize("body, names", [
    ("\n  arc: work", "arc"),
    ("\n  arcs: arcs\n  session: log", "session"),
    ("\n  on: x", "True"),
], ids=["singular", "typo", "retyped-key"])
def test_an_unknown_layout_key_is_refused(tmp_path, body, names):
    message = _refused(tmp_path, _v2(body))
    assert "layout" in message and names in message and "arcs, sessions" in message


@pytest.mark.parametrize("body", [" arcs", " [arcs, sessions]", " 3", " ''"],
                         ids=["a-word", "a-list", "a-number", "empty-text"])
def test_a_layout_that_is_not_a_mapping_is_refused(tmp_path, body):
    assert "layout" in _refused(tmp_path, _v2(body))


@pytest.mark.parametrize("body", ["\n  arcs: log\n  sessions: log", "\n  arcs: Log\n  sessions: log",
                                  "\n  arcs: sessions", "\n  sessions: arcs"],
                         ids=["same", "same-but-for-case", "arcs-takes-the-default", "sessions-takes-the-default"])
def test_the_two_folders_must_differ_even_where_case_does_not_count(tmp_path, body):
    """`<root>/<x>/` cannot be both the no-arc entries and the parent of every arc — and on Windows
    and macOS `Log` and `log` are one folder."""
    message = _refused(tmp_path, _v2(body, arc_file="{arc}/c.md"))
    assert "layout" in message and "differ" in message


def test_every_layout_refusal_names_the_file(tmp_path):
    path = _write(tmp_path, _v2("\n  arcs: a/b"))
    with pytest.raises(RegistryError) as refusal:
        load_register(path, schemas=BOTH)
    assert str(refusal.value).startswith(f"{path}: ")


# ---- one spelling: an arc role lives in its arc's folder ---------------------------------------

@pytest.mark.parametrize("arc_file", ["{arc}/context.md", "work/{arc}/context.md", "arcs/x/{arc}/c.md",
                                      "Arcs/{arc}/context.md", "arcs/{arc}"],
                         ids=["no-parent", "another-parent", "deeper", "another-case", "the-folder-itself"])
def test_an_arc_role_must_sit_under_the_layouts_arc_folder(tmp_path, arc_file):
    """Step 1.2 accepted all of these; the handoff would have looked for `arcs/<name>/arc.yaml`."""
    message = _refused(tmp_path, _v2(arc_file=arc_file))
    assert "arc-status" in message and "arcs/{arc}/" in message and "layout" in message


def test_the_rule_follows_the_block_not_the_default(tmp_path):
    message = _refused(tmp_path, _v2("\n  arcs: work"))            # the role still says arcs/{arc}/…
    assert "arc-status" in message and "work/{arc}/" in message
    _load(tmp_path, _v2("\n  arcs: work", arc_file="work/{arc}/deep/context.md"))


# ---- the fence: what the handoff writes whole is no role's ---------------------------------------

@pytest.mark.parametrize("arc_file, shared_file", [
    ("arcs/{arc}/sessions/index.md", "context.md"),
    ("arcs/{arc}/Sessions/index.md", "context.md"),
    ("arcs/{arc}/arc.yaml", "context.md"),
    ("arcs/{arc}/ARC.YAML", "context.md"),
    ("arcs/{arc}/context.md", "sessions/LATEST"),
    ("arcs/{arc}/context.md", "sessions/notes.md"),
    ("arcs/{arc}/context.md", "sessions/deep/notes.md"),
    ("arcs/{arc}/context.md", "arcs/notes.md"),
    ("arcs/{arc}/context.md", "arcs/p3/context.md"),
], ids=["arc-entries", "arc-entries-case", "arc-metadata", "arc-metadata-case", "latest", "no-arc-entries",
        "no-arc-entries-deeper", "the-arcs-folder", "one-arcs-folder-as-shared"])
def test_a_role_may_not_point_into_what_the_handoff_owns(tmp_path, arc_file, shared_file):
    """Entries, LATEST and arc.yaml are written whole by the handoff; a role edits a region. And a
    SHARED role inside `<arcs>/` would be an arc file found by `ref:` markers (ARC-D7)."""
    assert "layout" in _refused(tmp_path, _v2(arc_file=arc_file, shared_file=shared_file))


@pytest.mark.parametrize("arc_file, shared_file", [
    ("arcs/{arc}/sessions.md", "context.md"),            # a file named like the folder is not in it
    ("arcs/{arc}/notes/arc.yaml", "context.md"),         # only the arc folder's own arc.yaml
    ("arcs/{arc}/context.md", "session/notes.md"),
    ("arcs/{arc}/context.md", "sessions.md"),
    ("arcs/{arc}/context.md", "config/sessions/notes.md"),   # only the root's sessions folder
    ("arcs/{arc}/context.md", "arcs.md"),
], ids=["a-file-named-sessions", "arc-yaml-deeper", "another-folder", "a-root-file-named-sessions",
        "sessions-deeper", "a-file-named-arcs"])
def test_the_fence_is_no_wider_than_the_folders(tmp_path, arc_file, shared_file):
    _load(tmp_path, _v2(arc_file=arc_file, shared_file=shared_file))


def test_the_fence_follows_the_block(tmp_path):
    renamed = "\n  arcs: work\n  sessions: log"
    _load(tmp_path, _v2(renamed, arc_file="work/{arc}/sessions/index.md", shared_file="sessions/notes.md"))
    assert "layout" in _refused(tmp_path, _v2(renamed, arc_file="work/{arc}/log/index.md"))
    assert "layout" in _refused(tmp_path, _v2(renamed, arc_file="work/{arc}/c.md", shared_file="log/notes.md"))


def test_the_fence_ignores_case_in_the_blocks_own_names_too(tmp_path):
    renamed = "\n  arcs: Work\n  sessions: Log"
    assert "layout" in _refused(tmp_path, _v2(renamed, arc_file="Work/{arc}/log/index.md"))
    assert "layout" in _refused(tmp_path, _v2(renamed, arc_file="Work/{arc}/c.md", shared_file="log/notes.md"))
    assert "layout" in _refused(tmp_path, _v2(renamed, arc_file="Work/{arc}/c.md", shared_file="work/notes.md"))


@pytest.mark.parametrize("role", ["log-entry", "header-current-session", "header-current-layer"])
def test_a_role_schema_2_no_longer_consumes_is_refused_not_ignored(tmp_path, role):
    """Schema 2 writes each session as an entry file and has no session-log header. A role nothing
    consumes loads fine and is silently ignored — declaring it is what creates the silence."""
    text = _v2() + f"  {role}:\n    scope: shared\n    file: session-log.md\n"
    message = _refused(tmp_path, text)
    assert role in message and "schema 2" in message


def test_schema_1_keeps_those_roles_and_gets_none_of_this(tmp_path):
    """"A v1 register loads unchanged" — a `layout:` key there is not read, and nothing is fenced."""
    text = ("version: 1\nlayout:\n  arcs: a/b\nroles:\n"
            "  log-entry:\n    file: .claude/session-log.md\n"
            "  header-current-session:\n    file: sessions/LATEST\n")
    register = _load(tmp_path, text)
    assert register.version == 1 and register.layout is None
    assert set(register) == {"log-entry", "header-current-session"}


# ---- the layout travels with the register -------------------------------------------------------

def test_one_arcs_register_keeps_the_layout(tmp_path):
    """`instantiate` builds a NEW Register; the layout must not be shed there as a plain copy sheds
    the version."""
    register = _load(tmp_path, _v2("\n  arcs: work\n  sessions: log", arc_file="work/{arc}/context.md"))
    assert instantiate(register, "p3").layout == Layout(arcs="work", sessions="log")


def test_a_register_built_in_code_has_the_default_layout_under_schema_2_and_none_under_1():
    assert Register({}, version=2).layout == Layout()
    assert Register({}, version=1).layout is None


# ---- the paths the code derives -----------------------------------------------------------------

def test_the_code_derives_its_paths_from_the_block(tmp_path):
    default = _load(tmp_path, _v2())
    assert arc_folder(default, "oficina-p3") == "arcs/oficina-p3"
    assert arc_metadata_file(default, "oficina-p3") == "arcs/oficina-p3/arc.yaml"
    assert arc_sessions_folder(default, "oficina-p3") == "arcs/oficina-p3/sessions"
    assert shared_sessions_folder(default) == "sessions"

    renamed = _load(tmp_path, _v2("\n  arcs: work\n  sessions: log", arc_file="work/{arc}/context.md"))
    assert arc_metadata_file(renamed, "p3") == "work/p3/arc.yaml"
    assert arc_sessions_folder(renamed, "p3") == "work/p3/log"
    assert shared_sessions_folder(renamed) == "log"


def test_a_role_and_the_code_agree_on_where_an_arc_is(tmp_path):
    """The seam the block closes: load -> instantiate -> the role's file is inside `arc_folder`."""
    register = _load(tmp_path, _v2("\n  arcs: work", arc_file="work/{arc}/context.md"))
    role_file = instantiate(register, "p3")["arc-status"]["file"]
    assert role_file == arc_folder(register, "p3") + "/context.md"


@pytest.mark.parametrize("name", ["../p3", "p3/sessions", "", ".", "{arc}", " p3"],
                         ids=["parent", "two-segments", "empty", "here", "placeholder", "leading-space"])
def test_a_path_is_never_derived_from_a_name_that_is_not_one_folder(name):
    register = Register({}, version=2)
    for derive in (arc_folder, arc_metadata_file, arc_sessions_folder):
        with pytest.raises(RegistryError, match="arc name"):
            derive(register, name)


def test_schema_1_has_no_arcs_and_no_entry_folders():
    register = Register({}, version=1)
    for derive in (lambda r: arc_folder(r, "p3"), lambda r: arc_sessions_folder(r, "p3"), shared_sessions_folder):
        with pytest.raises(RegistryError, match="schema 2"):
            derive(register)
