# Overlays — Quick Memory

*Working memory for the overlay SYSTEM. Current-state only, keep under ~30 lines —
concepts live in `KNOWLEDGE.md`, chronology in `git log -- overlays/`.*

## Current State (2026-07-09, session 111)

- **Scope note:** the `session-tracking` overlay has its own memory —
  `overlays/session-tracking/.memories/{QUICK,KNOWLEDGE}.md`. This file is the system only.
- **Installer capabilities:** six install categories; `--verify` (see below);
  `customizable:` keep-regions (T-61) — `_extract_regions` / `_splice_regions` /
  `handle_customizable` in `lib/actions.py`. **`customizable:` now has ZERO call-sites**
  (`resume.sh` became a shim); that is the healthy steady state for an escape hatch.
- **Discriminating signals (T-80a, session 111):** `manual_if_exists` records `SAME`
  when the installed file is EOL-normalized-identical to source (was: unconditional `TODO`);
  `customizable:` decision-3 records `INFO … no-op` when the overlay default is already
  present verbatim, else `WARN-CLOBBER`. **Silence only on proof of safety** —
  `WARN-CLOBBER` means "cannot prove safe", not "will destroy". Helpers `_same_content` /
  `_reset_is_provable_noop` in `lib/actions.py`.
  ⚠️ **This is NOT T-54.** T-54 asks for a `--force-manual` override and is still unbuilt.
  Three session-111 commits mislabel the identical-file fix as T-54.
- **session-tracking is a PACKAGE (v11, R-D9):** code ships via
  `uv tool install --editable overlays/session-tracking` (entry point `st-handoff`);
  the overlay installs config + docs only. `always_user_files:` removed. The shim resolves
  `st-handoff` first, so all repos run the package; the legacy `~/.claude/tools/handoff/`
  copy is a dormant fallback and can be deleted.
- **`--verify` (T-82):** three questions, one per ownership — overlay-owned files byte-diff
  (gates); merge_sections version marker (gates); user-managed files record non-gating
  `EXPECTED` and are protected by the **locator contract** (`verify_locators:`): every
  register role must resolve, write roles gate (`BROKEN`), read-only advise (`ABSENT`).
  Exits 0 on all five repos. It found the starter templates did not satisfy their own
  register — a fresh install's first handoff would have failed on four roles.
- **Who answers off the v11 layout (AB-D42; slice M2's `--verify` part, landed 2026-12-23, `8b9fa67`):** a manifest key,
  `other_layouts: served_by:` (session-tracking alone), hands every checkout that is not v11 to the package.
  `lib/layouts.py` asks once, before the header: v11 = the engine's default root with a schema-1 register, or with no
  register and a v11 tracking file. There today's code runs byte for byte. Elsewhere `--verify` prints
  `st-tracking install --check` as rows (exit 0 only for `checked`), and an install, `--dry-run`, `--stage`,
  `--apply-plan` are REFUSED, exit 1, nothing written — **a NEW repository too: a fresh session-tracking install is
  `st-tracking install` now.** Where the installer's own question fails (a register that does not load, a root that
  cannot be told) it answers itself: one `BROKEN` row, or `REFUSED`, "mend it and run again". The installer CALLING the
  package's install is the rest of M2, after 5.2. **Until 5.4, on this machine: no overlay install in a v11 repository
  once llm has migrated, and no `st-tracking install` at user level before 5.2** — each replaces the one handoff skill
  in the home folder. Tests: `test_other_layouts.py`. Kept probe, git-ignored, this machine:
  `.claude/local/session-arcs-phase3/tools/m2v-probe.sh`.
- **Tests: 296 total** (verified 2026-07-21; stale since 2026-12-23, when the installer suite alone grew
  by 110) via `make -C overlays test` —
  `test-ref-indexing` (bash, 9) + `test-session-tracking` (pytest, 214) +
  `test-installer` (pytest, **183** on 2026-12-23, about 45 s: `test_other_layouts.py` 109, `test_verify.py` 25,
  `test_customizable.py` 21, `test_merge_stage_apply.py` 13, `test_signals.py` 10, `test_backends.py` 5).
  Bare `make` prints help;
  `ARGS='-k x'` filters one suite. Not a test: `test-merge-plan.py` (manual Ollama
  diagnostic, network).
- **ref-indexing overlay:** v4 — hermetic overlay-shipped suite at `files/tests/`.
  PR **#63** (`feat/t42-ref-lookup-paths`) is **CLOSED** (verified 2026-07-21).
- **session-tracking overlay:** v11 (packaging flip + config-driven resume), installed and
  committed in all five repos. `--verify` exit 0 everywhere. **PR #71 MERGED** —
  `src/` **is** on master, so the old "checking out master breaks `st-resume`" hazard is
  **resolved** and the editable install is safe on any branch.
- **Deferred:** **T-83** install-time baseline / lockfile — the installer records nothing about
  what it installed, so `manual_if_exists` cannot tell "source moved since you reconciled" from
  "legitimately differs" (7 unconditional `[TODO]`s across 4 repos). `dpkg` conffiles are the
  prior art. Plan: `docs/plans/overlay-install-baseline.md`; sequence T-54 after it.
  **T-81** `--mode ai` cannot be previewed (`--dry-run` never calls the model) and did not finish.
- **Deferred:** T-76 shared model-registry library (triggers: first non-Ollama provider in LTG,
  first external adopter, or a third internal consumer). Until then: when evolving
  `ai-backends.yaml`, check LTG's `config.yaml` vocabulary first — no gratuitous divergence.
- **Discipline (recurring):** a new suite must be listed in `run-all-tests.sh`, or it runs green
  while testing nothing. Never propagate an overlay without `--verify` or a per-file `cmp`.

- **A `sections/*.md` edit does NOT propagate without a manifest `version:` bump** — half-applies
  and reports success. And `--target` must be the real repo root (`expenses/code`, not
  `expenses/`). Both: KNOWLEDGE.md § "Merge Markers for Versioning" (`ref:overlay-merge-markers`).

- **Drift copies on `/mnt` are bound by the disk, not the CPU** (2026-12-24): fourteen test files side by side took twice
  their time with the CPU 70% idle — size a side-by-side run by the disk.

## Deeper Memory → KNOWLEDGE.md

Concept-organized semantic memory: system rationale, merge markers, AI merge mode, manifest
schema (6 categories), install levels, customizable keep-regions, `--verify` design, product
topology rule, test convention. Each section is `ref:`-keyed with "Source / more detail" pointers.
