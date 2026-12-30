---
handle: ARCS#4
title: 'T-245 measured and re-cut: the other four repositories migrate first (AB-D46)'
written: 2026-12-30T19:47:00-03:00
summary: |-
  The overlay installer was measured for T-245, and the choices were put to the user before anything was built. The user's word that no work is done in the four v11 repositories until they migrate took away the reason to serve both layouts: step 5.4 goes first, T-245 follows it and serves the new layout alone, and the code both installers hold goes to a small shared package. Recorded as AB-D46; no code changed.
---

### Context

The session resumed on `feat/installer-calls-install` with T-245 next. The build it was cut for is no longer next, so 5.4 starts on a branch of its own.

### What Was Done

- docs(session-arcs): 5.4 goes first; the overlay's call of st-tracking install is re-cut (AB-D46)
- Measured T-245, read-only on the repositories: 66 scratch worlds, isolated home, two whole runs equal. Off v11 the installer refuses in all 21 combinations of world and option and writes nothing; `st-tracking install` serves a new, a migrated and a store checkout; T-225's five defects all reproduce; the overlay's own copy of the package taken first cures the older copy and the empty folder on the import path; `agent_targets` removed changes no output and no file. Kept, git-ignored: `.claude/local/session-arcs-phase3/tools/t245_probe.py` and `reports/4.1-M2c-0-measure-out.txt`.
- Rewrote plan row 5.4 (migrate, not reinstall), amended the order, and re-cut T-245 and T-225 in the task list.

### Decisions Made

- 5.4 goes before the rest of M2, 4.4, 4.5 and the Phase 4 Exit: the four repositories hand off nothing until they migrate, and no work is done in them before. Told: they migrate before the acceptance harness exists, so one at a time.
- T-245 after 5.4, for the new layout alone: the overlay calls `st-tracking install` and says so where the `st-*` commands are missing; its v11 code and files, and `agent_targets`, are deleted. The cost of the first cut lay in serving two layouts.
- The generic code (the marked block, backups, comparison, dry run, report) goes to a shared package both installers depend on, so that `ref-indexing` does not come to need session-tracking.
- Four of T-225's five are mended before either of the other two overlays is next installed; the CRLF rewrite stays, since CRLF can break a shell script.

### Gotchas

- A v11 scratch world needs `session-context.md` or `session-log.md` in `.claude/`: without one the installer takes the repository for a new one and refuses (`tasks.md` does not count).
- `st-tracking install` replaces our block in a rules file with no backup of it: a hand edit inside the block is lost unless git has it. Skills are always backed up, never over an earlier backup.
