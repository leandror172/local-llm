# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 BEGUN — its first slice, T-171, landed 2026-12-16 (AB-D26, AB-D33); next step 4.1 on the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-16 — Session 162: Session-arcs v12 — T-171 LANDED — with no setting a checkout finds its own `.tracking/` (AB-D26, AB-D33 with six rulings); measured, built, reviewed, mended and checked; the mutation table 1152 of 1152

---
## 2026-12-16 - Session 162: Session-arcs v12 — T-171 LANDED — with no setting a checkout finds its own `.tracking/` (AB-D26, AB-D33 with six rulings); measured, built, reviewed, mended and checked; the mutation table 1152 of 1152

### Context

A new conversation after `/clear`, on session 161's Next: T-171 (AB-D26), the slice before step 4.1. The user's word mid-task: the advisor is free to use; subagents do the tasks and the coding, not Fable, scoped, told what to read (the code standards and `.memories` included), their memory suggestions judged by the main session. Ultracode on.

### What Was Done

- **T-171 LANDED (`f573b5d`):** with neither setting naming a root, a checkout uses `.tracking/` when that folder holds a register, else `.claude/` — nothing to configure, and each work tree finds its own. With it: `init --external` refuses a clone that tracks in either folder; a `.tracking/` that cannot be opened is refused by name; two registers in one checkout are said in one line; four sentences that had become false are mended (T-161 closed).
- **Measured first** by two Opus agents who did not see each other's work — one ran every command in 24 worlds (a kept probe, `tools/layout-probe.sh`), one read the code — and they named the same hole in `init`, the same four sentences and the same blind spot. The suite and the whole mutation table on a CRUDE lookup moved for one fixture only, before any contract was written.
- **Built** by one Opus builder; **reviewed** by three reviewers split by question, a verifier each and a critic: nothing moved for a `.claude/` repository in 96 commands; three defects of the change, eight blind spots of its tests.
- **The mends were made by the main session** (the user's choice): their builder had been stopped by a safety classifier after 63 tool calls, right after a "no verdict" on an Edit of its own scratch file. An Opus checker who had not written them then found every finding closed, one real defect in the mends (`init` beside an unreadable `.tracking/` though a setting named the root) and four gaps of the tests; all five closed.
- **The numbers, all the main session's own runs on the tree that landed:** the suite on a copy 2908 passed, 23 skipped; the mutation table 1152 of 1152, whole, after the last change of `src/`; the in-repo replay 24 of 24 and the five repositories 5 of 5 identical; the new test file 140 tests, rows LF1–LF55.
- **The whole table found what nothing else did:** row B8's set had shrunk with its anchor intact — an older test passed for another cause (`AttributeError` of another attribute); mended.
- **35 local-coder verdicts recorded** (29 of the builder, 6 of the main session and the stopped one).

### Decisions Made

- **The user's (AB-D33), six:** the two-registers line is said where the conflicted-copy warning is, and `list`, `--region`, harvest stay silent; all four false sentences mended in this slice; the installer and the migration write `.tracking/.gitignore`, never a handoff; row 4.7 — `init` seeds the starter files into a store it CREATES; a `.tracking/` that cannot be opened is refused, no folder chosen; a register named explicitly silences the line, and a refusal names that file.
- **The user's:** after the stop, the main session makes the mends, the handoff payload written first and not run; land, commit and hand off when the runs end clean.
- **Claude's, told:** an UNCOMMITTED register makes `.tracking/` the root only in the checkout that holds it, with no warning elsewhere — plan row 5.2 now says the migration commits the register with the files, and that a branch without that commit goes on with `.claude/`.

### Next

- **Step 4.1 — `agent_targets` made live (the installer) — only on the user's go-ahead.** It also teaches `--verify`'s locator contract schema 2, and creates `.tracking/` with its `.gitignore` (T-189, ruled).
- **Row 4.7 is RULED, not built:** `st-tracking init --external` seeds a starter register, `resume.yaml`, `context.md` and `tasks.md` into a store it creates — needed before 4.6 and 5.5; it may go first, being small.
- **Not pushed:** five commits of sessions 160 and 161, and this session's.

### Gotchas

- A reviewer's driver names the copy it reviewed in its code: re-point a COPY of it, or the check compares the old tree with itself and passes.
- A lookup that FINDS a folder makes a test world that named the folder by a setting unable to tell "named" from "found": give such a world both folders.
- A late change of `src/`, however small, means the whole mutation table once more (about two hours in eight groups).
- The in-repo replay needs more than five minutes while the table runs beside it; start it in the background.
