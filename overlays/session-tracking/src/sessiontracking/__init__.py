"""Session-tracking: deterministic session continuity tooling for Claude Code repos.

Two products over one primitive:

    register/   where a tracked region lives + how to resolve it   (primitive)
      ^     ^
    handoff/  resume/                                              (products)

`handoff` writes regions at session end; `resume` reads them at session start. They share
`register` and know nothing of each other.

Distribution (R-D9, docs/plans/resume-config-steps.md): **code ships as a package, config
ships as an overlay.** This package carries no per-repo state; a repository's `registry.yaml`,
`resume.yaml` and CLAUDE.md section are installed per-repo by `install-overlay.py`. What the
package does ship is under `assets/` (AB-D7): `assets/starter/` holds the schema-2 starter — a
register, `resume.yaml`, `context.md`, `tasks.md` — which `st-tracking init --external` seeds into a
store it creates (row 4.7; `store/starter.py`).
"""

__version__ = "11.0.0"
