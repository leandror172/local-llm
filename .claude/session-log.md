# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way — steps 3.1, 3.4, 3.2 and 3.3 built, T-177 fixed; the wording slice (T-175), its pins (T-205) and the T-190 fixes (T-194, T-195, T-196 — AB-D31) landed; next — the Exit of Phase 3; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-14 — Session 159: Session-arcs v12 — T-194, T-195 and T-196 BUILT, REVIEWED TWICE and LANDED (AB-D31) — git is handed a letter-case pathspec, a ref is asked under both spellings, an arc is named by its folder; four builders, two reviews, one measurement; the whole mutation table 1046 of 1046

---
## 2026-12-14 - Session 159: Session-arcs v12 — T-194, T-195 and T-196 BUILT, REVIEWED TWICE and LANDED (AB-D31) — git is handed a letter-case pathspec, a ref is asked under both spellings, an arc is named by its folder; four builders, two reviews, one measurement; the whole mutation table 1046 of 1046

### Context

A new conversation after `/clear`. A safety classifier stopped the main session's first response during orientation (the seventh stop of this work — right after it printed the task lines T-194 to T-198 and a listing of scratch folders; nothing had been dispatched or changed); the user said "continue" and the same conversation ran to this handoff with no further stop. The user's opening word — subagents do the tasks and the coding, model and effort the main session's choice, each brief naming the files to read (the code standards and `.memories`), each report carrying memory suggestions the main session judges and applies — answered T-198's question for the T-190 fixes.

### What Was Done

- `427a223` docs(session-arcs): AB-D31 — what git is handed, measured with more than one path in a call (the decision record and the measured facts in the package's KNOWLEDGE.md)
- `d931bc9` the change itself — T-194, T-195 and T-196's code half: 15 files under `src/`, `tests/mutate_goldens.py`, and two new test files (`tests/test_paths_git_is_handed.py`, 89 cases; `tests/test_paths_not_ascii.py`, 7)
- `d78aef9` docs(memories): the package's QUICK.md and KNOWLEDGE.md after the landing
- **The first build** — ONE Fable builder (effort high) on `.claude/local/session-arcs-phase3/briefs/T-190-fixes-build-4.md`, in a scratch copy: cut by the account's 5-hour usage limit after 97 tool calls and 101 minutes, with everything built and its report empty. The main session re-ran every figure from the tree and the builder's own output files, and re-anchored row TI7 (the contract removes the line it mutated)
- **The first review** — three unanchored Opus reviewers on a frozen copy (every path git is handed or printed, enumerated; the commands through the doors; the tests and rows), each followed by a verifier: ONE defect of the change, **B1** — with the index at `.claude/Sessions` and the disk at `.claude/sessions`, a handoff answered `committed` without its new session entry, because git names an UNTRACKED file by the disk's letters and the contract's rule (the index's spelling, AB-D29) had been measured with one pathspec a call; plus A2 (a ref whose tree holds the given spelling is lost), B2, B3 and six blind verdicts
- **The measurement, before any fix was designed** — ONE Opus agent: `.claude/local/session-arcs-phase3/tools/git-multipath-probe.sh` (seven index/disk worlds, five candidate spellings, every git call the engine makes with a path, the undo, a ref's tree; three runs equal, one the main session's). ONE rule was right in every cell — `:(top,icase,literal)<path>` with `--no-literal-pathspecs` — and the review's own proposed fix fails at `commit`. The main session's `git-multipath-extra-probe.sh` then measured what was left: Git for Windows 2.55.0 agrees with git 2.34.1 cell for cell; git's letter-case magic folds ASCII letters only; the root must stay `.`
- **The fix round, in three parts, each ONE Opus builder (effort high) on a written contract, each re-run by the main session** — part 1 the rule (its first step a checkpoint: the crude change run through the reviewers' reproductions and the in-repo replay before any test was written); part 2 an arc named by its folder, the guard for a name outside ASCII, the pins of T-195's sites; part 3 the second review's findings
- **The second review** — two Opus reviewers on the frozen third candidate, each with a verifier: NO defect of the change; every finding of the first review closed; two small questions of the contract (D1, built; D2, documented); five drifts no test reddened (E1 to E4, E6 — all pinned in part 3); five pre-existing issues, the same on both engines (filed below)
- **The last verification, on the final tree** — the in-repo replay 24 of 24 and the five-repository resume replay 5 of 5 IDENTICAL; the suite 2662 passed / 23 skipped on a copy (2664 / 21 in the checkout after the landing); the cost on this drive, the median of ten — `st-resume` and a staged handoff unchanged, `st-arc list` about 50 ms more; **the WHOLE mutation table, 1046 rows in eight groups side by side: 1044 caught exactly, and two older rows whose red sets had changed without going stale** (TI14 gained two tests, CF56 lost two) — re-derived by the main session with the reason beside each row, re-run alone: 1046 of 1046
- **The landing** — ONE step, by a script that refuses unless the checkout's tracked `src/` and `tests/` are unchanged and exactly 18 files differ (its first dry run refused, for the install's untracked `egg-info`); every landed file compared with the candidate's
- **The local coder** — 56 test bodies and functions on `my-python-q25c14-16k` across the four builders (8 used as returned, 44 improved, 4 rejected), every verdict block relayed by the main session

### Decisions Made

- **AB-D31 (the user, six items, each Claude's recommendation taken):** (1) on a disk that ignores letter case every pathspec is `:(top,icase,literal)<path>` with `--no-literal-pathspecs` before the subcommand; (2) a read on a ref's tree asks the index's spelling AND the given one in one process; (3) at most one `git ls-files` per adapter, plus one after each switch; (4) an arc is named by its FOLDER's spelling in subjects and answers; (5) a part of a path with a character outside ASCII is spelled as the disk lists it before the magic is applied; (6) the message of a failed git step keeps echoing the arguments git was really given. AB-D29's rule is replaced
- **Claude's choices, told to the user and not ruled:** D1 built as "the arc function answers for a FOLDER" (a FILE of that name does not rename the typed arc); D2 only DOCUMENTED (a path absent from disk is asked on a ref under the given spelling alone — closing it would move a pinned decision, "a part not on disk stays as given"); the fix round cut in three parts; no third full review (part 3 adds pins and moves one lookup, and each closure was checked by the reviewer's own drift as a mutation row)
- The user's word at the end: land, three commits, push, hand off — and file the second review's five pre-existing findings as tasks

### Next

- **The Exit of Phase 3**, on the user's go-ahead — `docs/plans/session-arcs-build.md`, the Phase 3 table. T-177 is fixed and T-194 to T-196 are landed: nothing known stands before it
- T-200 stays open by ruling (no agent writes any part of that test file); T-198 is answered for the T-190 fixes and open only for T-200
- T-190 is DONE and NOT ticked: the handoff refused its tick (`task id T-190 matched 3 checklist items`) — the id also opens the lines of T-196 and T-198 within the checkoff locator's first 40 characters. It can be ticked by id only once T-198 is closed, or by hand
- Awaiting a ruling, new: D2 — should a read on a ref ask the index's spelling for a path that is NOT on disk too?
- Not filed, for the user's word: `SubprocessGit.subfolders` asks a folder's spellings once PER REF (a disk question inside a loop over refs — a cost, found by row GP5); `tracked([])` starts one `git ls-files` for an empty input; a task whose TITLE opens with another task's id makes that id's tick ambiguous (T-190 above)
- For the user to remove or keep: `/home/leandror/st-194H-ext4.d7RTFX`, an ext4 scratch folder a builder left OUTSIDE the workspaces tree
- Awaiting a ruling, carried: T-206, T-207; whether `bind` should refuse an unmerged old branch under an external store at all; slice C's zero-ahead wording; T-173, T-174; row 4.7; the "Claude's choices" of AB-D25, AB-D26, AB-D28 and plan row 3.3; slice B's in-repo bind answer

### Gotchas

- A null from a workflow agent is not always a safeguards stop: the workflow's completion notice names a usage-limit cut in its `failures` line. A Fable builder and a Fable main session draw on ONE 5-hour window
- The contract's rule was built on an unmeasured sentence TWICE (the disk's spelling; then the index's spelling, measured with one pathspec a call) — and the review's proposed fix was a third. Measure a spelling rule with MULTI-path calls and through commit and undo
- The whole mutation table is the only thing that finds a row whose red set CHANGED without its anchor going stale: TI14 and CF56, both older rows over files no builder was asked to run
- An input made uniform at a boundary hides what lies behind it from every test that varies that input: once the arc's name is its folder's, the door that types `ALPHA` no longer reaches git's spelling rules — pin those at the adapter
- `env -C <dir>` does not move the shell's glob: `tests/test_[a-g]*.py` was expanded in the caller's folder and pytest said `no tests ran` with exit 0 — run `bash -c 'cd <copy> && …'`, and make every summary line say how many passed
- A builder cut off with its work done had written nothing to its report: "written as you go" needs "each section the moment its work is done", and a first step that is a checkpoint written down before anything else
- The machine hibernated for two and a half hours in the middle of the second review and a row run: everything resumed, and no row was misjudged
- `xargs command sed` fails (`command` is a shell builtin), and a `cd` inside a compound command moved the session's working folder again — absolute paths, always
