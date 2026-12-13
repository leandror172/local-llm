# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way — steps 3.1, 3.4, 3.2 and 3.3 built, T-177 fixed; the wording slice (T-175) landed; T-194 and T-195 parked by the user; next: the user's decisions on how the owed tests and fixes get built (T-198, T-205), then the Exit, which waits on them; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-13 — Session 157: Session-arcs v12 — the wording slice (T-175) LANDED — the whole mutation table 972/972, reviewed with no defect; the T-185 lead-in kept by the user; three pins owed (T-205), their builder stopped

---
## 2026-12-13 - Session 157: Session-arcs v12 — the wording slice (T-175) LANDED — the whole mutation table 972/972, reviewed with no defect; the T-185 lead-in kept by the user; three pins owed (T-205), their builder stopped

### Context

The session began on the evening of 2026-12-12 with the usage limit nearly spent: the token-free half of the work ran overnight and a scheduled wake-up resumed it on 2026-12-13.

### What Was Done

- feat(session-tracking): what the commands say under an external store — the wording slice lands (T-175, AB-D30), `0a04d92`: 18 files in ONE step (8 of `src/`, 8 existing test files, 2 new), by a script that refuses unless the checkout is clean and exactly 18 files differ; the suite in the checkout 2536 passed / 21 skipped, as predicted; both wording probes on the checkout identical to the candidate's (26 differing places under a store, three in-repo)
- docs(session-arcs): the wording slice landed — AB-D30, T-175's five steps, T-202 to T-205, the package's memory, the index, `3a64783`
- T-175 step 1: the 493 rows the frozen candidate's table lacked, run overnight by label (`run_rest.py`, beside the candidate) — 970/970 in all, each label caught once
- Step 2, the review that was owed: two Opus reviewers who had not read the builder's report — one finishing the open leads of the reviewer the wrap-up had cut off, one comparing every printed sentence with the approved text — each one's findings re-run by a verifier, three by the main session: no defect of the change; a fourth in-repo change (the T-185 lead-in), three drifts no test reddens, two readings for a ruling, conventions, an older defect of `start --from`
- Step 3: the candidate to land built by the main session — the frozen candidate plus item 2b, four files apart, the two rows lifted byte for byte — its prediction written first: WDB1 and WDB2 caught, the suite 2534 passed / 23 skipped, the whole table 972/972
- One docstring of `console.py` narrowed after the table ran ("THE fold" became "the fold of a store's sentence"): compiled code identical, no row stale, row WD35 run on that tree
- The fix round for the three drifts written as a contract (`briefs/T-175-fix-round.md`) and NOT built: its Opus builder was stopped by a safety classifier at its first Write; nothing was written, it was not relaunched, the user ruled to land without the pins (T-205)
- The kept `unusable-store-probe.sh` mended: it matched the old words of the not-a-store sentence and failed on the new engine; it now knows both wordings, exit 0 on both engines
- Filed T-202 to T-205; the package's QUICK and KNOWLEDGE, the index and AB-D30 updated

### Decisions Made

- The user, 2026-12-13: KEEP `--region`'s lead-in on the T-185 refusal — a fourth in-repo change beside the three the approval counted; AB-D30 says so now
- The user, 2026-12-13: land the slice WITHOUT the review's three pins; T-205 holds them, and how they get built is the user's decision, as with T-198 and T-200
- Claude's choices, not ruled: the review split in two by question, on Opus at high effort; the fix round scoped to ONE new test file with rows of its own, so that no older row needed re-deriving; the narrowed docstring landed on the compile comparison plus row WD35, not on a second whole table; the conventions (T-203) and `start --from` (T-202) filed, not fixed; the probe taught both wordings rather than re-keyed on the folder's classification

### Next

- The user's decisions first: how T-205's pins, T-200's behaviour tests and the T-190 fixes (T-194, T-195, T-196's code half) get built after five stops (T-198); the two readings of T-204
- Then the Exit of Phase 3, which waits on those
- Awaiting a ruling, carried: whether `bind` should refuse an unmerged old branch under an external store at all; slice C's zero-ahead wording, T-173, T-174, row 4.7, AB-D25's and AB-D26's choices, slice B's in-repo bind answer
- `feat/session-arcs` is ahead of `origin` by this session's commits: push at the user's word

### Gotchas

- A Write to a scratch folder can get "no verdict" from the permission check too: the fifth stop came right after one. The same morning four agents on read-only review briefs ran 206 tool calls to their end
- A scheduled wake-up fires, but its first heavy call can fail unattended: the 02:09 restart stalled until the user said "try again" at 08:30. Nothing was lost because the overnight work was a CPU job logging to disk
- Import `mutate_goldens` from a frozen tree only under `python3 -B`: run as a script it writes no bytecode, imported as a module it would
- "Is this task id free?" must look at task LINES: T-175's own new text named T-205 and tripped a substring check before anything was written
- The table ran on one tree and a docstring changed after: say which tree each number comes from
