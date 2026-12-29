"""The environment every process the engine starts runs in (T-177, ruled 2026-12-12).

git lets environment variables override the folder it runs in. ``git rebase --exec`` and some hooks export them,
so a command given ``--repo-root X`` from inside repository Y would read Y, or commit into it, and report success.
``git_environment`` is the process's environment WITHOUT the variables that name a repository: the folder a
process runs in is then the only answer to "which repository". Everything else passes through.

``git rev-parse --local-env-vars`` is git's own list of the variables bound to one repository. Every name on it is in
one of the two lists below — what the engine removes, and what it keeps, with the reason.
"""

from __future__ import annotations

import os
from typing import Dict, Mapping, Optional

#: Which repository, work tree, index or object store git uses: removed. ``GIT_NAMESPACE`` (which refs of a
#: repository are seen) is not on git's own list.
REPOSITORY_VARIABLES = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_COMMON_DIR",
    "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_INTERNAL_SUPER_PREFIX",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE",
    "GIT_REPLACE_REF_BASE", "GIT_NAMESPACE",
})

#: On git's list too, and kept: the first three carry the user's SETTINGS for this run (an identity,
#: ``safe.directory``), the last says how objects are read. None of them names a repository.
KEPT_VARIABLES = frozenset({"GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_NO_REPLACE_OBJECTS"})


def git_environment(environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """``environ`` — the process's own environment, read at each call, when none is given — without
    ``REPOSITORY_VARIABLES``, as a new dict."""
    given = os.environ if environ is None else environ
    return {name: value for name, value in given.items() if name not in REPOSITORY_VARIABLES}
