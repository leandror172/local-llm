# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 built; Phase 2 steps 2.1–2.4 built and pushed on feat/session-arcs; the Phase 2 Exit waits for the user's go-ahead and T-159's ruling on the reading-guide rows; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-09 — Session 149: Session-arcs v12 — Phase 2 steps 2.3 (the counting step kinds) and 2.4 (the watch list) BUILT

---
## 2026-12-09 - Session 149: Session-arcs v12 — Phase 2 steps 2.3 (the counting step kinds) and 2.4 (the watch list) BUILT

### Context

Resumed on session-arcs Phase 2 with steps 2.3 and 2.4 left; the user gave the go-ahead for both, ruled on each before any code, and asked for a push after each step.

### What Was Done

- test(session-tracking): step 2.3 — the counting steps' contract, and its tests red
- feat(session-tracking): step 2.3 — the two bash run: steps become step kinds
- docs(session-arcs): step 2.3 built — four rulings, the counting kinds, the coder's two attempts
- docs(session-arcs): step 2.3 — a counting step with no fallback prints nothing; say so
- test(session-tracking): step 2.4 — the watch list, end to end; no source change
- docs(session-arcs): step 2.4 built — no engine code, two rulings; the Exit's numbers are stale
- Measured before proposing 2.3, in all five repos: the block / whole-file open-task counts differ everywhere (llm 76 / 91, latent-topic-graph 9 / 31); the bash step's ref-key count included an empty key, two prose examples and two gitignored files
- The local coder: an oficina edit run failed (verdict 0, the module docstring's opening quotes broken in both iterations); a sync call for the part below the frozen header passed 90/90 (verdict 1); `ref_keys_in` then narrowed at two sites with 8 tests red on the delivered file
- Parity: `st-resume` old engine against new byte-identical in the five repos; with a scratch config swapping in the two kinds, each summary differs in the ref-key number alone
- Measured before proposing 2.4: a watch list needs no engine code — scaffolded, written, read from three vantage points, a stale shared base refused, printed by close
- The failed oficina run's commit pinned as `refs/oficina/sAQ_PkYlP2ShzGJOvYQ3kg`
- Pushed twice; `feat/session-arcs` at `75d0c72`

### Decisions Made

- 2.3 (user): the task count takes a `role:` and ships naming the append block; the ref-key count is native over git-tracked markdown; no resume.yaml schema bump; the shipped `files/resume.yaml` waits for 5.4
- 2.4 (user): a scenario test and a Done note, no source change; an arc's handoff writes the arc's own watch list, the shared list changes only for what concerns every arc — a rule for the skill (4.2) and the migration (5.2), not enforced
- Claude's: a step's sentence is `line:`, filled by literal replacement, never `str.format`; an absent block prints the step's fallback, not 0; the 5.4 recipe gives each counting step a fallback

### Next

- The Phase 2 Exit, only on the user's go-ahead — T-159 first: a proposed home for each of the 25 reading-guide rows, for the user to rule on
- Then a scratch schema-2 rendition of llm's files to count each arc's rows and measure the summary
- Read the 2.3 and 2.4 Done notes first, for the choices the user has not ruled on

### Gotchas

- A counting step with no `fallback:` prints nothing — the line vanishes where the bash step printed 0
- `tests/mutate_goldens.py` constants and row labels share one namespace: a reused `TW` sent seven rows to another test file, and `CC1`–`CC6` were used twice — both found by the table, neither by a green run
- A whole-file oficina edit can break a module docstring rather than delete it; the compile error then names a later line, so the repair iteration cannot find it
- A test that no plausible one-line change can redden was deleted rather than kept — it restated that an untouched file is untouched
