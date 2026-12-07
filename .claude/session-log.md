# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 in progress on feat/session-arcs (1.1–1.6 built, unpushed), 1.7 next on the user's go-ahead (AB-D20 decided); oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-06 — Session 146: Session-arcs v12 Phase 1 — step 1.6 built: session entries, the layout block, the handoff and harvest on schema 2; AB-D20

---
## 2026-12-06 - Session 146: Session-arcs v12 Phase 1 — step 1.6 built: session entries, the layout block, the handoff and harvest on schema 2; AB-D20

### Context

Continued the session-arcs v12 build on `feat/session-arcs` at step 1.6, the largest of Phase 1. The user answered four open choices before any code, redirected a fifth mid-turn (the entry folders), and decided a sixth on a measurement at the end. The advisor reviewed the plan before the transaction slice and the finished step after it.

### What Was Done

- docs(session-arcs): AB-D20 decided — the entry file's frontmatter, an arc's number, a closed arc, the run id, the layout block; later a sixth choice, harvest's drop rule
- step 1.6 slices A–C — run identity (a random suffix on run directories; a run is renamed, never moved inside another), `sessiontracking/entry.py`, and payload v2 on a path beside schema 1's
- step 1.6 — the register's `layout:` block: one spelling for the arc folder, a fence around what the handoff writes whole, and the three retired roles refused under schema 2
- step 1.6 slice D — `handoff/schema2.py`: `st-handoff --arc`, the branch guards called at stage and promote, the entry numbered at promote, `arc.yaml`'s boundary and phase, one commit with a `Handoff-Run:` trailer, a rollback that knows which files git has seen
- step 1.6 slice E — `st-harvest --arc` from the arc's recorded boundary, with the ancestry test and the legacy fallback; the step's Done note
- fix — four guards no test could make fail (from the second advisor review), and the claims the step had made false in code, memory and the design doc
- step 1.6 — harvest drops only what a handoff writes (AB-D20 (6)), re-measured 159 → 81 on the five repos
- Not a commit: three proofs that schema 1 did not move — session 145's real handoff replayed on two scratch repositories under both engines (same git tree), 272 retained payloads parsed under both parsers (0 differing), and resume plus `--verify` across the five repos
- Not a commit: the installed `st-resume --region`, `st-handoff --arc` and `st-harvest --arc` run end to end on a scratch schema-2 repository; the repo-wide suite run at the end, 1915 passing in six suites

### Decisions Made

- AB-D20 (1): an entry's frontmatter is `handle`, `title`, `written` with its UTC offset, `summary` — a date alone leaves same-day entries of different arcs unordered
- AB-D20 (2): an arc's number is its highest entry file plus one — nothing stored that the folder tells; a per-arc `LATEST` would guard a merge an arc cannot have
- AB-D20 (3): a handoff to a closed arc is refused
- AB-D20 (4): the run id is a `Handoff-Run:` trailer on schema-2 commits only; schema 1's title match stays as it is in the five repos, and its defect is filed (T-148)
- AB-D20 (5): the entry folders are named by a `layout:` block in the schema-2 register — the user's choice over folders fixed in code, which was Claude's first proposal
- AB-D20 (6): harvest drops a commit that touches only files a handoff writes, not everything under the tracking root — decided on the count of 159 commits, and built the same day
- The slug rule was Claude's to write (the user declined to code it): accents fold, any other run becomes one dash, cut at 40 with no dash left on the cut
- Recorded as Claude's choices, open to revisit: an unreadable `arc.yaml` anywhere refuses a no-arc handoff; `phase:` outside an arc is refused; `st-rotate` refuses a schema-2 repository for good

### Next

- Session-arcs step 1.7 — per-arc tasks, on the user's go-ahead; read the 1.7 row, the 1.6 Done note and AB-D20 first
- 1.7 inherits two things: `--amend` is refused under schema 2 until it says what an amend adds to, and `tasks-checkoff` is still a role name inside schema 1's collector
- Nothing is pushed — 44 commits on feat/session-arcs; P3 stays parked on feat/p3-d10-freeze

### Gotchas

- A new suite that passes on its first run has proved nothing — 46 of 46 did, holding four guards no test could make fail; the mutation rows and the second review found them
- Adding a test to a file changes what the older mutation rows of that file should predict — three went stale that way; re-derive the file's rows, not only the new ones
- A test that asserts a refusal by a prefix or one word is satisfied by a different refusal of the same input — three instances this session; assert the refusal's own words
- The exclusive create could not fire in any test because the number check refuses first — a last line of defence needs a fixture built around the moment it is for
- A rule measured at one tracking root was wrong at another — "touches only the tracking root" is right at `.tracking/` and drops a fifth of llm's commits at `.claude/`
- `harvest.main` binds its output streams at import, so `capsys` captures nothing — pass `out=` and `err=`
- A command given no `--repo-root` must resolve the work tree's top, not the current folder — the shell's cwd drifted into a subfolder several times this session
- PyYAML reads `handle: P3 #3` as `P3` (a comment) and writes a datetime with a space — the entry module checks the handle's pattern and has its own timestamp representer
- `expenses` keeps its tracking under `expenses/code` — a glob over repo roots found 201 retained payloads where there are 272
- The repo's hook blocks `git add .` even inside a scratch repository under the scratchpad — name the paths
