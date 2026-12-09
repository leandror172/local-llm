# session-tracking overlay — Quick Memory

*Working memory. Current-state only, keep under ~30 lines — chronology lives in
`.claude/archive/session-tracking-handoff-history.md`; concepts in `KNOWLEDGE.md`.*

## Current State (2026-07-09, session 111)

- **Version:** v11 — **R-D9 packaging flip.** Code ships as the `session-tracking` Python
  package; the overlay installs config + docs only. `always_user_files:` is gone.
  Installed + committed in **all five repos**; `--verify` exit 0 everywhere.
- **Engine:** `uv tool install --editable overlays/session-tracking` → entry points
  `st-handoff` / `st-resume` / `st-harvest` / `st-rotate`. **`st-harvest` and `st-rotate` exist
  only on `feat/session-arcs` until it merges (5.1)** — on master their launchers fail to import.
  `st-rotate` has no launcher until `uv tool install --editable` is re-run. Since step 0.7 the
  source `SKILL.md` calls `st-harvest` and the two `.sh` are thin wrappers — none of it propagated
  until 5.4 (AB-D13), so `--verify` shows exactly three DIFFs everywhere. **The PACKAGE is not
  held back by AB-D13** — it is live in all five repos whenever llm has this branch checked out:
  since step 1.3 the verifier counts `arc:` block markers as well as `ref:`, so a handoff payload
  that spells either marker literally (comment syntax and all) in its prose is refused; and since
  step 1.4 `st-resume --region <role>` prints one region under a `base:` hash (not yet used by the
  skill — 4.2); since step 1.5 a payload block may carry that base, on its role header
  (`## role: <name> base: <hash>`), and the handoff refuses a stale one — optional under
  register schema 1. Shim order: `st-handoff` → source tree → legacy
  `~/.claude/tools/handoff/` (dormant fallback). **PR #71 is MERGED and `src/` is on
  master** (verified 2026-07-21), so the editable install is safe on any branch — the
  old "checking out master breaks `st-resume` in four repos" hazard is resolved.
  The legacy `~/.claude/tools/handoff/` copy still exists on disk and is now deletable.
- **Layout:** `src/sessiontracking/{register,handoff,resume}`. `register/` = `registry_io`
  + `locator` — the primitive both products import; products never import each other.
  `pyproject.toml` at the overlay root; tests in `tests/`.
- **resume is config-driven (R-D1/R-D2):** `files/resume.yaml` (ships via
  `manual_if_exists`) lists steps — `text` / `region` / `log_next` / `git_log` /
  `git_status` / `run`. `region:` names a **register role**, resolved through the SAME
  `locate()` the handoff writes with. A step earns a fixed kind when the overlay owns the
  invariant it depends on; `run:` is the escape hatch. `resume.sh` is a thin shim.
- **Every repo invokes the handoff identically** — no `--registry`. The engine resolves
  `<repo-root>/.claude/handoff/registry.yaml`. The home repo is not special; it holds a
  register copy like any consumer. `--registry` survives for a register living elsewhere.
- **Schema guard:** `load_register` refuses an unrecognised `registry.yaml: version:`
  (exit 2); an absent version means schema 1. Three version facts, never conflate: package
  `--version` (machine-global) ≠ `registry.yaml: version:` (per-file contract) ≠ CLAUDE.md
  `<!-- overlay:session-tracking vN -->` (per-repo config generation).
- **Tests:** 1670 in the package (21 skipped), plus 9 ref-indexing and 73 installer
  (`overlays/scripts/run-all-tests.sh`, verified 2026-12-08); mutation table 539 rows
  (`overlays/scripts/mutate-goldens.sh`, ~20 min — over the foreground cap: run ONE copy in the
  background and do not edit `src/` or `tests/` while it runs). The root `make test-overlays` does NOT forward `ARGS` —
  narrow with `overlays/scripts/test-session-tracking.sh -k …`.
- **Schema-2 tasks and `--amend` exist since step 1.7** (AB-D21): `handoff/tasks.py`,
  `tests/test_register_tasks.py`, `test_handoff_v2_tasks.py`, `test_handoff_v2_amend.py`.
- **An arc that has moved on elsewhere is refused (AB-D23)** — by a schema-2 arc handoff and, since
  T-154 (a), by `st-arc close` and `bind`: another ref closed or re-bound it in a commit HEAD lacks.
  The rule is `arcs/elsewhere.py` (`news_elsewhere`): the arc's ONE file read on every ref in two
  git processes, never fetched (0.27 s on 34 refs; `scan_arcs` took 1.4 s). **A leftover of a
  rebase or squash-merge is NOT news (AB-D24):** its record's text is in HEAD's history of the file
  and it never saw a later state; a ref that undid a move (bind away and back) still is.
- **`st-resume ARC` exists since step 2.1** (`resume/cli.py`, `steps.py`, `arcref.py`,
  `arcwhere.py`): resume.yaml's v1 step list under a schema-2 register — a `scope: arc` role reads
  the named arc's file (skipped when no arc is named), `log_next` reads the newest session ENTRY.
  An arc not in the working tree is read from the ref that names itself as its branch (local
  before remote-tracking; none or several is refused). The summary opens with the arc and where
  the checkout stands, plus a `!` line per ref of the arc's branch holding commits HEAD lacks.
  `resume/arcref.py` imports `handoff.gitio` — a known layering exception.
- **Two generated views since step 2.2** (`resume/arcviews.py`), as resume.yaml step kinds —
  `arcs` (open arcs on every ref, with N ahead of `origin/HEAD`'s branch / merged / no current
  branch) and `recent_sessions` (`count:`, default 5; newest entries across arcs from this checkout
  plus each open arc's bound branch). Neither is in the shipped `files/resume.yaml` yet (AB-D13).
  `keys.scan_arcs` now costs three git processes whatever the number of refs (0.3 s on 34).
- **Two counting step kinds since step 2.3** (`resume/counts.py`), new kinds of resume.yaml
  `version: 1` — `open_tasks` (`role:` + `line:`; an append role counts its block, a checkoff role
  its whole file) and `ref_keys` (`line:`; ref blocks of git-TRACKED markdown, an opening marker
  alone on its line, one `git grep`). A `line:` is filled by literal replacement of `{count}` and
  `{key}` and checked at load. They replace the two bash `run:` steps, but NOT in the shipped
  `files/resume.yaml` before 5.4 (user ruling). An absent block prints the step's `fallback:`,
  not 0 — and NOTHING when the step has no fallback, so give each one.
- **The watch list is configuration, not code** (step 2.4): two register roles (one shared, one
  arc-scoped, `replace`) and two `region` steps; pinned end to end by `tests/test_watch_list.py`.
  **Rule (user, 2026-12-09), for the skill and the migration, not enforced:** an arc's handoff
  writes the arc's own list; the shared list changes only for what concerns every arc.
- **`tests/mutate_goldens.py` constants and row labels share ONE namespace** — a reused name
  silently points rows at another test file (`TW`, step 2.4), a reused label hides a row in the
  output (`CC1`–`CC6`, step 2.3). Grep the file for the name before adding one.
- **A whole-file oficina edit can BREAK a module docstring, not only delete it** (step 2.3): the
  opening quotes became a comment mark in both iterations, so nothing compiled and the loop never
  saw a test. What worked: ask for the part of the file BELOW the frozen header and assemble it.
- **`st-arc` is complete since step 1.8** (`src/sessiontracking/arcs/`, AB-D22): `start
  [--worktree]`, `adopt`, `bind`, `close`, `list`, schema 2 only, each writing subcommand ONE
  commit or nothing. Its launcher is on PATH only after `uv tool install --editable` is re-run.
  Phase 1's exit test is `tests/test_arc_exit.py`. Fixtures use the key `ZZ`: never write an id of
  a live arc key (`P3`) in tracked text — `tests/test_live_key_examples.py` pins it.
- **Key files:** `pyproject.toml`, `src/sessiontracking/`, `tests/`, `manifest.yaml`,
  `files/handoff/run-handoff.sh` (shim), `files/registry.yaml`, `files/resume.yaml`,
  `files/resume.sh` (shim), `files/rotate-session-log.sh`,
  `files/handoff-harvest.sh` (boundary `^chore(session-handoff): session `),
  `files/session-handoff/SKILL.md`.
- **Gotcha (recurring):** never run the installer to "just refresh the engine" without
  `--dry-run` + diff-review — it also reconciles project-level files.
- **Gotcha (SKILL shadow):** `SKILL.md` installs via `user_files` = skip-if-present, so a
  **project-level copy shadows the global and silently stops updating**. llm's was three
  versions stale (documented a `stage_failed` status the CLI never emits). Removed session
  111. Do not create one unless the repo genuinely needs a different skill.
- **Deferred:** local-model Placer (E1–E2) fills the value-only payload schema;
  Increment-4 separate-window synthesis (documented only); **T-83** install-time baseline
  (`docs/plans/overlay-install-baseline.md`).

## Deeper Memory → KNOWLEDGE.md

Concept-organized semantic memory: pipeline map, the register (safety boundary +
customization seam), invariants, payload contract, CLI + failure taxonomy, storage
topology, distribution, operational hazards. Each section is `ref:`-keyed and ends with
"Source / more detail" pointers.
