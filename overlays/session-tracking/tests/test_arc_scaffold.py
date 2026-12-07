"""A new arc's folder, derived from the register (session-arcs step 1.8, slice A; AB-D22 (2), ARC-D7).

`scaffold_arc(register, name, meta)` returns — without writing — `{path under the tracking root:
text}`: the arc's `arc.yaml`, and for every arc-scoped role its file: a plain `# <name>` title, then
for each distinct `ref_block` key a `## <key>` heading over an EMPTY marker pair with the ARC prefix.
A `checklist` role adds nothing but the file's existence. Several roles on one file make one file;
two roles on one block make one pair.

**Proof by construction:** the scaffold runs `locate` for every arc role of `instantiate(register,
name)` against what it generated, and refuses (`ScaffoldRefusal`) a role it cannot satisfy — one
whose locator raises, or finds anything but the empty block the scaffold wrote (a `structural`
pattern that happens to match a heading of its own). A checklist role's proof is that its file is
in the result: it cannot be located with no task in it.

Markers are built from `MARKER_PREFIXES` here too, never spelled. Self-contained on purpose — the
mutation tool copies one test file plus conftest.py.
"""

from datetime import date
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta, dump_arc, parse_arc
from sessiontracking.arcs.scaffold import ScaffoldRefusal, scaffold_arc
from sessiontracking.handoff.verifier import block_markers
from sessiontracking.register import instantiate, is_task_append, load_register, locate, task_files
from sessiontracking.register.locator import MARKER_PREFIXES

REF, ARC = MARKER_PREFIXES
NAME = "oficina"
META = ArcMeta(key="ZZ", status="open", branch="feat/oficina", created=date(2026, 12, 7), title="oficina — context")

SHARED = ("  current-status:\n    scope: shared\n    file: context.md\n"
          "    locator: {type: ref_block, key: current-status}\n    write_mode: replace\n"
          "  backlog:\n    scope: shared\n    file: tasks.md\n"
          "    locator: {type: ref_block, key: backlog}\n    write_mode: append\n"
          "  shared-done:\n    scope: shared\n    file: tasks.md\n"
          "    locator: {type: checklist, scope: file}\n    write_mode: checkoff\n")
ARC_ROLES = ("  arc-status:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
             "    locator: {type: ref_block, key: status}\n    write_mode: replace\n"
             "  arc-reading-guide:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
             "    locator: {type: ref_block, key: reading-guide}\n    write_mode: replace\n"
             "  arc-watch:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
             "    locator: {type: ref_block, key: watch-list}\n    write_mode: replace\n"
             "  arc-watch-more:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
             "    locator: {type: ref_block, key: watch-list}\n    write_mode: append\n"
             "  arc-backlog:\n    scope: arc\n    file: arcs/{arc}/tasks.md\n"
             "    locator: {type: ref_block, key: backlog}\n    write_mode: append\n"
             "  arc-done:\n    scope: arc\n    file: arcs/{arc}/tasks.md\n"
             "    locator: {type: checklist, scope: file}\n    write_mode: checkoff\n")


def _register(tmp_path: Path, roles: str = SHARED + ARC_ROLES, top: str = ""):
    path = tmp_path / "registry.yaml"
    path.write_text(f"version: 2\n{top}roles:\n{roles}", encoding="utf-8")
    return load_register(path, schemas=(2,))


def _pair(key: str) -> str:
    return f"<!-- {ARC}:{key} -->\n<!-- /{ARC}:{key} -->\n"


def _block(key: str) -> str:
    return f"\n## {key}\n\n{_pair(key)}"


EXPECTED = {
    "arcs/oficina/arc.yaml": dump_arc(META),
    "arcs/oficina/context.md": f"# {NAME}\n" + _block("status") + _block("reading-guide") + _block("watch-list"),
    "arcs/oficina/tasks.md": f"# {NAME}\n" + _block("backlog"),
}


def _refused(register) -> str:
    with pytest.raises(ScaffoldRefusal) as caught:
        scaffold_arc(register, NAME, META)
    return str(caught.value)


CANNOT = "a new arc's file holds only what the scaffold writes"


# ---- what the scaffold holds --------------------------------------------------------------------------

def test_the_scaffold_is_arc_yaml_and_one_file_per_arc_file(tmp_path):
    assert scaffold_arc(_register(tmp_path), NAME, META) == EXPECTED


def test_its_arc_yaml_reads_back_as_the_meta(tmp_path):
    assert parse_arc(scaffold_arc(_register(tmp_path), NAME, META)["arcs/oficina/arc.yaml"], source="x") == META


def test_shared_roles_add_nothing(tmp_path):
    assert all(path.startswith("arcs/oficina/") for path in scaffold_arc(_register(tmp_path), NAME, META))


def test_a_file_with_only_a_checklist_role_is_its_title(tmp_path):
    roles = ("  arc-done:\n    scope: arc\n    file: arcs/{arc}/done.md\n"
             "    locator: {type: checklist, scope: file}\n    write_mode: checkoff\n")
    assert scaffold_arc(_register(tmp_path, roles), NAME, META) == {
        "arcs/oficina/arc.yaml": dump_arc(META), "arcs/oficina/done.md": f"# {NAME}\n"}


def test_the_layout_names_the_arcs_folder(tmp_path):
    register = _register(tmp_path, ARC_ROLES.replace("arcs/{arc}", "work/{arc}"), top="layout: {arcs: work}\n")
    assert sorted(scaffold_arc(register, NAME, META)) == [
        "work/oficina/arc.yaml", "work/oficina/context.md", "work/oficina/tasks.md"]


def test_the_output_is_byte_stable(tmp_path):
    register = _register(tmp_path)
    first, second = scaffold_arc(register, NAME, META), scaffold_arc(register, NAME, META)
    assert first == second and list(first) == sorted(first)
    for text in first.values():
        assert text.endswith("\n") and "\r" not in text and "\n\n\n" not in text


def test_the_input_register_is_not_changed(tmp_path):
    register = _register(tmp_path)
    before = {name: dict(role) for name, role in register.items()}
    scaffold_arc(register, NAME, META)
    assert register == before and register["arc-status"]["file"] == "arcs/{arc}/context.md"


# ---- the round trip: what the register's readers and writers find in it ---------------------------

def test_every_arc_role_is_found_in_the_scaffold(tmp_path):
    """A schema-2 handoff's region half locates every arc role it writes — here, by `locate` itself."""
    register = _register(tmp_path)
    files = scaffold_arc(register, NAME, META)
    own = instantiate(register, NAME)
    for role, spec in own.items():
        if spec["scope"] != "arc":
            continue
        assert spec["file"] in files, role
        if spec["locator"]["type"] == "checklist":
            continue
        region = locate(spec, files[spec["file"]])
        assert (region.kind, region.interior) == ("ref_block", ""), role


def test_the_task_files_are_the_scaffolds_and_its_append_role_files_tasks(tmp_path):
    register = _register(tmp_path)
    files = scaffold_arc(register, NAME, META)
    own = instantiate(register, NAME)
    assert [task.file for task in task_files(own)] == ["tasks.md", "arcs/oficina/tasks.md"]
    assert "arcs/oficina/tasks.md" in files
    assert is_task_append(own, "arc-backlog") and is_task_append(register, "arc-backlog")
    assert not is_task_append(own, "arc-watch-more")


def test_markers_are_arc_markers_and_the_verifier_counts_them(tmp_path):
    files = scaffold_arc(_register(tmp_path), NAME, META)
    assert len(block_markers(files["arcs/oficina/context.md"])) == 6   # three blocks, open and close
    assert len(block_markers(files["arcs/oficina/tasks.md"])) == 2
    every = [marker for text in files.values() for marker in block_markers(text)]
    assert every and all(f"{ARC}:" in marker and f"{REF}:" not in marker for marker in every)


def test_two_roles_on_one_block_make_one_marker_pair(tmp_path):
    text = scaffold_arc(_register(tmp_path), NAME, META)["arcs/oficina/context.md"]
    assert text.count(f"<!-- {ARC}:watch-list -->") == 1 and text.count("## watch-list") == 1


# ---- a role the scaffold cannot satisfy -----------------------------------------------------------

@pytest.mark.parametrize("locator", [
    "{type: field, label: Phase}",
    "{type: structural, pattern: '^### Notes', occurrence: 1, position: after}",
    "{type: structural, pattern: '^## ', occurrence: 1, position: after}",
    "{type: magic}",
], ids=["field", "structural", "structural-matching-a-scaffold-heading", "unknown-type"])
def test_an_arc_role_the_scaffold_cannot_satisfy_is_refused(tmp_path, locator):
    roles = ARC_ROLES + (f"  arc-phase:\n    scope: arc\n    file: arcs/{{arc}}/context.md\n"
                         f"    locator: {locator}\n    write_mode: replace\n")
    reason = _refused(_register(tmp_path, roles))
    assert "role 'arc-phase' (arcs/oficina/context.md)" in reason and CANNOT in reason
    assert "an arc role may use a ref_block locator" in reason


def test_a_shared_role_of_any_locator_is_not_the_scaffolds(tmp_path):
    roles = ARC_ROLES + ("  phase:\n    scope: shared\n    file: context.md\n"
                         "    locator: {type: field, label: Phase}\n    write_mode: replace\n")
    assert scaffold_arc(_register(tmp_path, roles), NAME, META) == EXPECTED
