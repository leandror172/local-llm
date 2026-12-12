# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way — steps 3.1, 3.4 and 3.2 built and pushed on feat/session-arcs, with T-190 (the project is the work tree's top; paths by identity) built but not yet reviewed; next T-193, T-190's review and the whole mutation table, then 3.3 and the Exit, with T-177 before the Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-11 — Session 154: Session-arcs v12 — step 3.2 built, reviewed and fixed (st-resume asks the store check); T-190 built with it, not yet reviewed; AB-D27; T-190 to T-193 filed

---
## 2026-12-11 - Session 154: Session-arcs v12 — step 3.2 built, reviewed and fixed (st-resume asks the store check); T-190 built with it, not yet reviewed; AB-D27; T-190 to T-193 filed

### Context

Resumed from session 153's Next — step 3.2, the usable-store check in `st-resume` — on the user's go-ahead. The user allowed the advisor, subagents of any model (Fable included) briefed with the files to read and reporting memory suggestions, and the local models; Fable's usage limit and a safeguards stop moved the day's subagents to Opus. Ultracode was on from the build onward.

### What Was Done

- docs(memories): session 154 — step 3.2 and T-190, in the package's and the repo's quick memory
- docs(session-arcs): step 3.2 measured, built, reviewed and fixed; AB-D27; T-190 built; tasks T-190 to T-193
- fix(session-tracking): every command's project is its work tree's top; paths compared by identity (T-190)
- feat(session-tracking): st-resume asks whether its tracking store can be used (step 3.2)
- Measured first (an Opus agent; kept tool `.claude/local/session-arcs-phase3/tools/unusable-store-probe.sh`): `st-resume` in 20 unusable-store states — the main session re-ran it and got the same table
- The user ruled from that table (AB-D27): refuse only the unreadable (and T-185), one `!` line otherwise, `--region` refuses as the handoff does, rewording is its own slice; later the build's two corners (any failed load; "two arcs" first) — kept
- Step 3.2 built by an Opus workflow (builder, read-only critic, one gap round) — its first builder was stopped by a safeguards flag and the fallback resumed the work; verified by the main session: suite 2169, both replays identical, the probe's 72 commands as the contract says
- Reviewed: four unanchored lenses on a frozen snapshot, a reproducer per lens on both engines, a completeness critic and three follow-ups — 32 findings, 6 refuted
- Fix round K1–K9 (an Opus workflow); the main session re-ran the suite (2195), both replays, the probe (216/216), 46 flagged mutation rows (46/46), and each closure against the reviewers' own reproductions
- The user ruled the review's choices: (f) the reader-side guard and (g) the fold kept, (h) T-190 fixed everywhere before the commit, (i) the inherited GIT_DIR left with T-177
- T-190 measured (an Opus measurer, an independent enumerator, a gap round; kept tool `tools/path-identity-probe.sh`), built by an Opus workflow, and verified by the main session: suite 2223, both replays identical, the 3.2 probe 216/216 with +1 git process per `--repo-root` command, every door equal to its control, the new file 24 red / 4 green on the pre-T-190 copy
- The root `.memories/QUICK.md`'s mention of a subagent transcript reworded (numbers kept), and every brief now forbids opening transcripts and agent logs (plan § "How every step is built"; the delegation-brief memory)

### Decisions Made

- AB-D27 — the user's rulings: (1) refuse only what cannot be read or would be read wrongly; (2) `--region` refuses as the handoff does; (3) the lead-in, then the store's sentence word for word; (4) rewording is its own slice; (a) any failed load and (b) "two arcs" first — kept; (f) the guard and (g) the fold kept; (h) T-190 now; (i) GIT_DIR with T-177
- Commit and hand off after the main session's verification of T-190; T-190's review, the whole mutation table and the full memory pass go to the next session (the user)
- Step 3.2 committed from a frozen copy of the tree taken before T-190 (`git hash-object -w` + `update-index --cacheinfo`) — two honest commits from one working tree

### Next

- T-193 first: the user decides how the letter-case tests stop leaving folders under /mnt/i/workspaces/tmp
- T-190's unanchored review, and the WHOLE mutation table (808 rows, about 90 minutes, one copy in the background)
- Then step 3.3, the wording slice (T-175), the Exit — T-177 before it
- Carried for a ruling: slice C's zero-ahead wording; T-173, T-174; row 4.7; AB-D25's and AB-D26's choices; slice B's in-repo bind answer

### Gotchas

- A workflow's fallback resumed a builder that SAFEGUARDS had stopped: agent() returns null for a rate limit and a safeguards stop alike — never resume automatically
- ref-lookup.sh <key> answered current-status with a review report's quoted command (it does not skip .claude/local/) — fetch regions with st-resume --region <role>
- Comparing two probe runs needs the run folder AND line-start commit ids masked: byte counts follow the path length
- Every builder reused a scratch folder despite the brief (disclosed each time); T-190's case tests leave 13 folders per run (T-193); harvest.main's docstring still says --repo-root defaults to the cwd
- The five-repo replay's llm byte count follows the working tree between runs — compare the two arms of one run, never two runs
