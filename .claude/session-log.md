# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way — steps 3.1, 3.4, 3.2 and 3.3 built, T-177 fixed; the wording slice (T-175) built and not landed; T-194 and T-195 parked by the user; next: land the wording slice, then the Exit, which waits on T-194 and T-195; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-12 — Session 156: Session-arcs v12 — T-177 fixed, step 3.3 and T-201 built; git is handed its index's spelling (AB-D29), T-194 and T-195 parked; T-196's test half; the whole mutation table run; the wording slice ruled (AB-D30), built, not landed

---
## 2026-12-12 - Session 156: Session-arcs v12 — T-177 fixed, step 3.3 and T-201 built; git is handed its index's spelling (AB-D29), T-194 and T-195 parked; T-196's test half; the whole mutation table run; the wording slice ruled (AB-D30), built, not landed

### Context

Two conversations of 2026-12-12 under one handoff: the first fixed T-177 and built step 3.3 and T-201 and ended without one; the second picked up at the T-190 fixes.

### What Was Done

- T-177 fixed (`14d225e`): every process the engine starts runs without the variables that name a repository (`gitenv.git_environment`); landed without its behaviour tests (T-200), with a structural scan of every process start (`bd6bcf7`)
- Step 3.3 built and live (`ff4241a`; AB-D28, five rulings): a sync tool's conflicted copy of a tracking file refuses the command that uses the file and warns otherwise; T-201 (`a1cf5ab`): a fresh history leaves such copies out and names them
- T-194's planned fix was measured before it was built and is wrong: git needs the spelling its INDEX holds, not the disk's (kept probe `tools/git-spelling-probe.sh`, twelve cells); the user ruled AB-D29; the new contract is `briefs/T-190-fixes-build-2.md`
- Its builder (Opus) was stopped by a safety classifier at its second step, having read only the brief; the user parked T-194 and T-195
- T-196's test half landed (`30b9bc0`), built by a Sonnet subagent in a scratch copy and re-run by the main session: 42 passed, 4 of the new tests red without the index question, TI1 to TI17 17/17 with their sets unchanged; suite 2481 to 2494
- The whole mutation table ran on `a11fa50`, the first whole run since step 3.2: 927/928; the miss, XR25, had been a NameError since T-190 and is mended (`7eb2de4`)
- The wording slice (T-175): every sentence printed by the real commands in throwaway worlds (kept probes `tools/wording-probe.sh` and `tools/wording-probe-inrepo.sh`), the proposal put to the user, all twelve rewordings, the two "ask the user before deleting" phrasings and item 2b approved (AB-D30)
- A Fable subagent built the slice in a scratch copy (`reports/T-175-report.md`); the main session cut the candidate from it (without 2b, which was approved only afterwards; rows XR25 and XU25 mended) and ran both probes and the whole suite on it: 26 differing lines under a store, each an approved sentence; in-repo exactly the three marked changes; 2532 passed / 23 skipped
- Not landed: the user wrapped up while the candidate's whole-table run (357 of 970 rows caught, none missed, when last read) and its one unanchored review were still running
- Records (`018a1e1`): AB-D29 and AB-D30 in the plan, T-175 / T-194 / T-196 / T-198 in the task list, the package's memory (its note that git needs the DISK's spelling corrected), the repository's memory

### Decisions Made

- AB-D29 (user): on a disk that ignores letter case the git adapter always asks git which spelling its index holds, at most one listing per adapter; rejected: asking only when the typed spelling differs from the disk's, which leaves two of twelve cells silently wrong
- AB-D30 (user): the twelve rewordings as proposed, the two "delete" phrasings in both layouts, and item 2b; with the tracking files in the repository nothing else moves
- The user: T-194 and T-195 are left for now after the fourth safeguards stop; the session is wrapped up before the candidate's long runs end, and the wording slice lands next session
- Claude's choices, revisit freely: row XU25 re-pointed at one direct test of the summary line's own fold instead of being retired; one unanchored reviewer for the wording slice instead of three; the sentence a schema-1 register in a store gets is left as it is

### Next

- Land the wording slice: T-175 lists the five steps (the rest of the whole table on the candidate, the review, item 2b added back, landing file by file with the suite and both probes on the checkout, the builder's memory texts)
- Then the Exit of Phase 3, which still waits on T-194 and T-195 (parked; the user says when and how, T-198) and on T-200's behaviour tests
- Awaiting a ruling: whether `bind` should refuse an unmerged old branch under an external store at all; carried: slice C's zero-ahead wording, T-173, T-174, row 4.7, AB-D25's and AB-D26's choices, slice B's in-repo bind answer

### Gotchas

- Edit nothing under `/mnt/i/workspaces/tmp/st-190f.TeWqiN/cand` before its whole-table log is complete: the rows already caught are valid for that tree only
- A brief's central rule can be false: T-194's "as the disk spells it" came from a review's proposal and was never measured; twelve cells in a scratch repository refuted it
- A mutation row can stop meaning what its label says while its anchor still matches (XR25, XU25): only running the whole table shows it
- A hook-rewritten shell call gets "no verdict" from the permission check and voids the check of every call sent beside it; briefs now say ONE Bash call per response and `command` before `git`, `diff`, `ls`, `wc`, `cat`, `sed`
- A probe's output must be identical on two runs of one engine before a diff between two engines means anything: the in-repo probe failed that at first, on short commit ids
