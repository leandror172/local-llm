"""Loads the session-handoff register's roles mapping from a YAML file.

Layering rule: this is the ONLY module in the primitive allowed to import PyYAML.
`locator` — the handoff's safety core — stays stdlib-only, and so does `schema`, which owns what a
register of each schema IS (step 1.2). This module reads the file, decides its schema, and refuses
one the CALLER cannot run (fail closed — see `schema`'s module doc).
"""

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise ImportError(
        "PyYAML is required for the session-handoff pipeline. "
        "Install it with: pip install pyyaml"
    ) from exc
from sessiontracking import fileio
from pathlib import Path
from typing import Dict, Any, Iterable

# RegistryError lives in `schema` (it raises it too); re-exported here, where callers import it from.
from .schema import (
    DEFAULT_TASK_KEY, SUPPORTED_REGISTER_SCHEMAS, Register, RegistryError, parse_layout, parse_task_key,
    refuse_misspelled_roles, refuse_unknown_keys_v2, validate_v2,
)

#: The schemas a caller runs unless it says otherwise. NOT the same as SUPPORTED_REGISTER_SCHEMAS:
#: see "three version facts" in docs/plans/resume-config-steps.md — the installed package is
#: machine-global, the schema is the per-file contract, and the CLAUDE.md
#: `<!-- overlay:session-tracking vN -->` marker is the per-repo config generation. Step 1.2 adds a
#: fourth: what this COMMAND can run, which is narrower than what the package can parse.
DEFAULT_SCHEMAS = (1,)

__all__ = [
    "DEFAULT_SCHEMAS", "SUPPORTED_REGISTER_SCHEMAS", "Register", "RegistryError", "load_register",
]


def _schema_of(data: Dict[str, Any], path: Path, schemas: Iterable[int]) -> int:
    """The register's schema, refused unless it is an integer this package knows AND the caller runs.

    An absent `version:` is schema 1 — the only schema that existed before step 1.2, so absence cannot
    prove incompatibility. A present version the package does not know is a hard stop: the repo's
    config and the installed package disagree, and silently guessing is how config drift becomes
    data loss. A known version the caller does not run is a different stop — nothing to upgrade.
    """
    version = data.get("version", 1)
    if type(version) is not int:  # `True == 1` and `2.0 in (1, 2)`: an `in` check alone accepts them
        raise RegistryError(
            f"{path}: register `version:` must be an integer, got {version!r} "
            f"({type(version).__name__})"
        )
    if version not in SUPPORTED_REGISTER_SCHEMAS:
        from sessiontracking import __version__ as pkg_version

        raise RegistryError(
            f"{path}: register declares schema version {version!r}, but the installed "
            f"session-tracking {pkg_version} understands schemas "
            f"{', '.join(map(str, SUPPORTED_REGISTER_SCHEMAS))}. These are different version facts: "
            f"the package is machine-global, the schema is this file's contract. Install a "
            f"session-tracking release that supports schema {version!r}, or migrate the register."
        )
    if version not in schemas:
        raise RegistryError(
            f"{path}: register schema {version} is known to this package, but this command runs "
            f"schema {', '.join(map(str, schemas))} only — it does not resolve schema-{version} "
            f"paths yet, and guessing would read or write the wrong file."
        )
    return version


def load_register(path: str | Path, *, schemas: Iterable[int] = DEFAULT_SCHEMAS,
                  whole_roles: bool = False) -> Register:
    """Load and parse a YAML file containing a session-handoff register.

    Args:
        path: A string or Path object pointing to the YAML file.
        schemas: The register schemas the CALLER can run. Default schema 1 only, so a consumer not
            yet taught schema 2 refuses it instead of joining its paths to the wrong root.
        whole_roles: True for a command that reads or writes regions: a role with no
            `file:`, `locator:` or `write_mode:` is refused too.

    Returns:
        The roles mapping, as a `Register` that also carries `.version` and `.loaded_from` (`path`).

    Raises:
        RegistryError: If the file does not exist, is invalid, declares a schema that is unknown or
            not in `schemas`, lacks required structure, or (schema 2) breaks `validate_v2`.
        ValueError: If `schemas` names a schema this package does not know — a caller bug.
    """
    schemas = tuple(schemas)
    unknown = [s for s in schemas if s not in SUPPORTED_REGISTER_SCHEMAS]
    if unknown:
        raise ValueError(f"schemas {unknown} are not known to this package")
    path = Path(path)

    if not path.exists():
        raise RegistryError(f"File not found: {path}")

    try:
        data = yaml.safe_load(fileio.read_text(path))
    except yaml.YAMLError as exc:
        raise RegistryError(f"Invalid YAML format in {path}") from exc

    if not isinstance(data, dict):
        raise RegistryError(f"Document must be a mapping, got {type(data)}")

    version = _schema_of(data, path, schemas)

    if "roles" not in data or not isinstance(data["roles"], dict):
        raise RegistryError("Missing 'roles' key or it is not a mapping")

    if version == 2:
        refuse_unknown_keys_v2(data, source=str(path))
        layout = parse_layout(data.get("layout"), source=str(path))  # before the roles: they are judged by it
        # Absent: the default. Stated with no value (None): refused, not defaulted.
        task_key = parse_task_key(data.get("task_key", DEFAULT_TASK_KEY), source=str(path))
        validate_v2(data["roles"], source=str(path), layout=layout)
        refuse_misspelled_roles(data["roles"], source=str(path), whole_roles=whole_roles)
        return Register(data["roles"], version=version, layout=layout, task_key=task_key, loaded_from=path)
    refuse_misspelled_roles(data["roles"], source=str(path), whole_roles=whole_roles)
    return Register(data["roles"], version=version, loaded_from=path)  # schema 1: no `layout:`, no `task_key:` is read
