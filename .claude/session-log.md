# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 0 built on feat/session-arcs (0.1–0.7, unpushed), Phase 1 next on the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-11-26 — Session 143: Session-arcs v12 Phase 0 built — 0.6 store seam, AB-D12 rollback restores HEAD, 0.7 wrappers, AB-D13 propagate at 5.4

---
## 2026-11-26 - Session 143: Session-arcs v12 Phase 0 built — 0.6 store seam, AB-D12 rollback restores HEAD, 0.7 wrappers, AB-D13 propagate at 5.4

### Context

Resumed session-arcs v12 Phase 0 at step 0.6 (the store seam). The user asked mid-session to read the relevant `.memories/` whenever looking into a folder; decided AB-D12 (fix the rollback now) and AB-D13 (build 0.7 in source, propagate at 5.4).

### What Was Done

- test(session-tracking): step 0.6 contract — the store seam, proved with real git (red)
- feat(session-tracking): step 0.6 — the store seam: the git adapter roots every path itself
- test(session-tracking): AB-D12 contract — the rollback restores HEAD, archive included (red)
- feat(session-tracking): AB-D12 — the rollback restores HEAD; the precondition covers archive/
- test(session-tracking): step 0.7 contract — the two scripts as thin wrappers over st-* (red)
- feat(session-tracking): step 0.7 — the two scripts become thin wrappers; Phase 0 built
- docs(session-arcs): step 0.7 row — two of the four .sh became POSIX wrappers, not four
- Measured AB-D12's live reach: the editable install means every repo already runs it; archive/ is clean in all five, and only one historical handoff (expenses s25, 2026-06-08) swept a non-rotation file into its commit
- Measured AB-D13's exit gate: `--verify` reports exactly three DIFFs in each of the five repos (the two wrappers + the user-level SKILL.md)

### Decisions Made

- AB-D12 (user): fix the pre-existing rollback defect in Phase 0 — restore HEAD with `checkout --no-overlay`, cover `archive/` in the precondition, report a failing rollback instead of raising
- AB-D13 (user): build 0.7 in source only and propagate at 5.4 — a wrapper over `st-harvest` would break harvest in all five repos whenever llm is on master; the `--verify` gate is restated as exactly three DIFFs, not waived
- No new tasks filed: the three follow-up candidates were offered and not confirmed — they are listed in current-status Next

### Next

- Session-arcs build Phase 1 (arcs, write side) — needs the user's explicit go-ahead; start from each Phase 0 row's Done note in docs/plans/session-arcs-build.md
- Open user choices: the two bash shims now or with Phase 4 (advised Phase 4); re-run `uv tool install --editable overlays/session-tracking` for the `st-rotate` launcher (optional before 5.4)
- P3 stays PARKED on `feat/p3-d10-freeze`: adopted as `P3` at 5.3, or its next handoff takes `s144` by hand — this session is `s143`

### Gotchas

- `git checkout -- <paths>` restores from the INDEX, not HEAD: after a `git add`, it "restores" the staged new content. A rollback test that fails before `add` cannot see this
- `git checkout --no-overlay HEAD -- <paths>` aborts the WHOLE restore if any pathspec is unknown to git (an untracked-only `archive/`) — name the archive only once it is staged
- A test that runs a shipped script inherits PATH and cwd: `test_harvest.py` passed on the INSTALLED `st-harvest`, and a `$PWD`-rooted wrapper bug would have rotated the caller's real repository
- `report.md` had two states, so every uncommitted run read "rolled back" — a third state was needed the moment a rollback could fail
- Porting a mutation row is a port too: R6 was `tr -d "\r"` (every CR); a trailing-only strip is a different drift, and the lone-CR golden's CR is mid-line
- An enumerated count I quoted to the user (AB-D13's "two DIFFs") was wrong by one — measure the gate before stating its size
- The hf-space copy of the session-tracking QUICK.md is not a verbatim mirror — compare before syncing it
