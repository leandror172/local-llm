# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way — steps 3.1, 3.4 and 3.2 built; T-190 built and reviewed, five defects open; next T-198 (how the fixes get built), T-177, T-194 to T-196 and the whole mutation table, then 3.3 (measured) and the Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-12 — Session 155: Session-arcs v12 — T-193 done; T-190 reviewed, five defects open; T-177 ruled "all of it, now", its builder stopped before it began; step 3.3 measured

---
## 2026-12-12 - Session 155: Session-arcs v12 — T-193 done; T-190 reviewed, five defects open; T-177 ruled "all of it, now", its builder stopped before it began; step 3.3 measured

### Context

Continued session-arcs Phase 3 from session 154's Next: T-193, then T-190's owed review.

### What Was Done

- T-193: each letter-case test of `tests/test_project_identity.py` removes the one folder it made, passed or failed (commit `1b879d7`); a guard test, shown red with the old behaviour put back; package suite 2224 passed, 21 skipped; 377 older folders before and after
- T-190's review: three unanchored reviewers on a frozen snapshot; A1 to A5 and C1 re-run by the main session on both engines; lens B PARTIAL (no drift run made)
- The contract for the fixes written (`.claude/local/session-arcs-phase3/briefs/T-177-T-190-fix.md`: PART 1 T-177, PART 2 T-190); its builder was stopped by safeguards before it wrote anything, and was not relaunched
- Step 3.3 measured over the five repositories, with a control (plan row 3.3)
- Tasks, plan and both memories brought up to date (commits `87a1835`, `26ae6ba`)

### Decisions Made

- User: a test may remove the one folder it made itself (T-193); the 377 older folders stay
- User: ALL of T-177 now — it supersedes AB-D27 (i), because a handoff was shown committed into the wrong repository
- User: after T-190 closes, step 3.3 is measured and its open choices shown before anything is built
- No relaunch and no multi-agent run after the safeguards stop; the user sent `/feedback` for request `req_011ChwWuWWrrYXbCo8xesqV8`

### Next

- The user decides how the T-177 and T-190 fixes get built (T-198); do not relaunch the builder unasked
- T-177, then T-194, T-195, T-196, then the WHOLE mutation table
- Then step 3.3's four open choices (plan row 3.3), the wording slice (T-175), the Exit
- Carried for a ruling: slice C's zero-ahead wording; T-173, T-174; row 4.7; AB-D25's and AB-D26's choices; slice B's in-repo bind answer

### Gotchas

- LIVE in all five repositories: do not hand off from inside `git rebase --exec` of another repository — the handoff is committed there and reports success (T-177)
- 17 of 17 mutation rows said nothing about five defects: the tests re-spelled only the folders above the project
- `git rev-parse --show-toplevel` answers `GIT_WORK_TREE`, not the folder it runs in
- `pytest --basetemp F` empties F first — never point it at `/mnt/i/workspaces/tmp`
- In auto mode one shell-hook rewrite (a bare `ls`) can void the review of every call sent beside it: `command ls`
