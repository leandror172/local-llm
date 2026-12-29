# llm/ — Quick Memory (repo root)

*Working memory for the repo. Injected into agents and chatbot. Keep under 30 lines.*

## Status

Layers 0-4 complete (of 10-layer plan). Infrastructure fully operational.
Layer 5+ active: expense classifier, chatbot Phases 1+2 (cross-repo context + LLM routing).
Session 59 (2026-05-04): LTG Phase 1 **fully closed**. All 3 freeze gates cleared.
**ref:ltg-extractor frozen**: qwen3:14b prose, qwen2.5-coder:14b code. ✅ Confirmed — session 74 benchmark closed M-P0a with NO SWAP.
Session 76 (2026-05-30): **14B num_ctx re-probe complete.** All models upgraded 16K→32K with q8_0 KV (dsc16→24K). 11 personas rebuilt. `scripts/run-ctx-probe.sh` added. LTG repo-separation gate note placed at Phase 6. Pre-session reading guide added to resume.sh.
Session 72 (2026-05-28): **LTG Phase 2 complete.** 69 topics, 8 files, 7/8 acceptance pass.
Session 73 (2026-05-28): **M-P0b complete.** Embedding upgraded bge-m3 (1024-dim) → **qwen3-embedding:8b (4096-dim)**. WARN verdict (load-time eviction only). `embed.py`/`store.py` config-driven.
Session 74 (2026-05-29): **M-P0a closed — NO SWAP.** `qwen3.6-coder:14b` phantom tag. Benchmarked DeepCoder-14B: 5/6 timeout at 500s, no think-suppression, intrinsic R1-distill overhead. `qwen2.5-coder:14b` remains primary coder. Side finding: `my-mcp-q25c14` uses wrong FastMCP API (P1 fix pending). Report: `ref:deepcoder-benchmark-decision`. **Next: fix mcp-q25c14 persona OR LTG Phase 3.**
Sessions 63-65 (2026-05-22): MCP Plans 1+2+3 complete — `refs`/`refs_root`, `output_file`/`output_only`,
`patch_file` tool. 29 green tests total. PRs #37 (Plans 1+2) and #38 (Plan 3) open, pending merge.
Session 68 (2026-05-26): Model survey complete. Key findings:
- **qwen3.6-coder:14b** — M-P0a closed NO SWAP (session 74); phantom tag on Ollama; `qwen2.5-coder:14b` confirmed primary coder
- **qwen3-embedding:8b** — ✅ adopted (session 73, M-P0b complete). Replaced bge-m3; MTEB 63.0→70.58; 1024→4096 dim.
- **llama4:scout** — new long-context capability (~200K–1M effective for RAG, advertised 10M); multimodal, fits 12GB (~10GB Q4)
- qwen3:14b still SOTA reasoning ≤14B; qwen3:4b-q8_0 still best classifier
- Full survey + advisor review: `docs/findings/model-updates-2026-05.md`
Sessions 75-82 (2026-05-29→06-02): infra (Ollama store→I:\, `q8_0` KV cache, tiny models pulled); **all 14B → 32K ctx**; **LTG extractor retrofit complete** (routing.py/schemas.py/ModelClient, 148 tests); **LTG Phase 3 anchor decisions FROZEN** (dual-path + alias-link; next = `anchors.py` TDD).
Session 83 (2026-06-04): **Session-handoff pipeline** side-track — Scope A design frozen (register-driven deterministic, no local model); `registry.yaml` + `(T-NN)` task IDs done.
Session 84 (2026-06-04): handoff pipeline **B2 safety core** — F1/F3/F4, 31 tests.
Session 85 (2026-06-05): handoff pipeline **B3 milestone complete** — F5 Mechanics / F6 Orchestrator+git adapter / per-run logging in `overlays/session-tracking/files/handoff/`, 53 tests green. Scope A spine functionally complete; next = B4 (F7 schema + SKILL rewrite).
Sessions 86–87 (2026-06-05/06): handoff pipeline **B4 complete — Scope A fully done, dog-food-validated.** F7 payload schema + `handoff.py`/`registry_io.py` entrypoint + `run-handoff.sh`; manifest install layout (register via `manual_if_exists` = Option C, propagate-with-flag); `SKILL.md` rewritten (decide content → one payload → one `run-handoff.sh` call). Clone dog-food found+fixed a real append/replace **newline-glue bug** F4 was blind to (`_normalize_block` at the `_collect_edits` seam); **77 tests green.**
Session 86 (2026-06-09): **flexible task ID checkoff** — checkbox-first locator (enumerates `- [ ]` lines, filters by word-boundary ID within first 40 chars); ID validation broadened `^T-\d+$` → `^[A-Za-z\d][A-Za-z\d.\-]*$`. Validated against tasks.md formats across 3 repos. **88 tests green.** Overlay bumped to v3. Synced to expenses, career-search, web-research. Distribution options analysis (9 options A–I) at `ref:overlay-distribution-options`.
Session 111 (2026-07-09): **session-tracking v11 — code ships as a package, config ships as an overlay.**
`overlays/session-tracking` is now a Python package (`src/sessiontracking/{register,handoff,resume}`,
entry points `st-handoff` / `st-resume`, `uv tool install --editable`). `register/` = `registry_io` +
`locator`, a primitive both products import; neither imports the other. `resume.sh` is a thin shim and
its sections are a step list in `.claude/resume.yaml`; `region:` steps name a **register role**, so read
and write share one `locate()`. `--verify` was permanently red since T-58 and now asks a different
question per ownership, plus a **locator contract** that found the starter templates never satisfied
their own register. Installed + committed in all five repos; `--verify` exit 0 everywhere.
Plan: `docs/plans/resume-config-steps.md`. Report: `docs/reports/session-111-report.md`.
*(Resolved 2026-07-11: PR #71 merged; post-handoff `resume.sh` + `--verify` acceptance passed — 7/7 checks, exit 0, 10/10 locators.)*
Session 112 (2026-07-11): **Coding-delegate grand vision authored** (name pending, V-D1): ollama-bridge
`generate_code`/`ask_ollama` → **async deliverable-run system** — submit → `run_id` → detached worker
loops coder model against the Layer-4 evaluator → Claude gates each deliverable (H1); autonomy = H2
behind the V-D2 "graduation" gate. Vision FOLDER `docs/vision/coding-delegate/` with its own `index.md`
(root index slimmed to a pointer — index split starts) + `.memories/QUICK.md`; 27 `ref:delegate-*` keys;
stances S1–S21, open V-D1–13; phases P1–P6 (**next: P1 plan** — async substrate; first client T-81).
Evidence: 2-agent prior-art comparison + clones survey (`docs/research/coding-subagent-*`), verdict
mining (10.7% coverage; ~1/3 of "improved" = compile-class). web-research field report shipped cross-repo.
Session 98 (2026-06-30): **`my-go-qcoder` HTTP 500 = host-RAM ENOMEM, NOT VRAM.** 30B partial-offload reads ~10–15 GiB of weights into RAM > old WSL2 15.5 GiB. **Fix = WSL `.wslconfig` memory=24GB (load-bearing).** T-67 ext4 store move EXECUTED (`/mnt/ollama-store/models`, ext4 vhdx on I:) but did NOT free RAM — Ollama keeps mmap off for partially-offloaded models on any fs; payoff was cold load 33s→15.6s + clean store. Health: `make -C ~/workspaces ollama-store-check`. See KNOWLEDGE.md "Host-RAM budget". **T-68 DONE (session, 2026-07-01):** reboot-persistence self-heals (udev `SYSTEMD_WANTS` recover service + attach-only logon task — device matched by UUID, survived a real reboot cold PASS incl. sde→sdd letter change); old 162 GB on I: reclaimed (394 GB free).

Session 125 (2026-07-21): **Verdict harness repaired (T-105). Coverage 9.6% → 18.7% (106/566).** *(One measurement, three published numbers — reconcile before citing: **9.6%** = 54/562 at investigation start · **10.2%** = 58/566 in the archived pre-backfill snapshot · **18.7%** = 106/566 post-repair. **48** prose verdicts were recovered; the findings doc's "49 recoverable" counts one that had already been captured before the repair.)* Every durable doc taught an inline phrase (`2 — ~300 est. …`) while the capture regex accepted only a `[VERDICT …]` block **taught nowhere durable**; the harness worked, it was never fed (live probe captured cleanly). **Judgeable set NARROWED — supersedes "0/1/2 on every local model output" above:** `generate_code` + `ask_ollama` per-call; **oficina per-RUN** via `run_result` (it bypasses the MCP tools via the `GenerateFn` seam); NOT summarize/translate/classify_text. **`call_id` replaces `prompt_hash` as verdict identity** — `prompt_hash` is a content address and collided (1 hash = 24 calls / 8 models), so a sweep could record exactly one verdict. The hook now injects **only on a confirmed response-content match, with no positional fallback** — a stale id mislabels, which is worse than a miss. **81.4% of calls carry no judgment at all**: format was the minority of the gap; gate deferred pending measurement. Findings `docs/findings/verdict-coverage-collapse-2026-07-21.md`, plan `docs/plans/verdict-capture-repair.md`.

Session 131 (2026-07-27/28): **P3-vs-P4 sequencing decided (P4 first) and P4 BUILT + ACCEPTED** —
judge gate + delivery report, T1–T9 on `feature/oficina-p4-judge-gate` (unmerged), suite 340→369.
**T-119 RESOLVED**: acceptance ran against the *real* leak (pinned ref + its run dir both survived,
so the actual objective was replayed) — the leak now scores `scope_adherence` **2** / `passed
False`, a real accepted edit **5** / True; A3–A6 20/20, A5 on live model calls. **Two findings the
fix depended on:** the unmodified `code-python` rubric scored the leak **5/5**, calling the pasted
tests *"a usage example"* — a greenfield rubric has no vocabulary for *unrequested* content, hence
the separate `evaluator/rubrics/oficina-edit.yaml`; and **a reviewing model must be shown the
CHANGE, not the RESULT** — with the delivered file plus drift metrics it still said "contains only
the requested change"; with the unified diff it caught it, at 33% fewer tokens
(`ref:judge-sees-the-change`). **T-122 measured:** the delegate can edit only **21/27** files on
the 16K coder, and the blocked set is oficina's own core — the envelope had been silently
*selecting* the work. Also: first llm-side **LTG usage guide**; T-125/126/127/128 filed.

Session 132 (2026-07-28): **P4 REVIEWED, SIMPLIFIED and RE-ACCEPTED LIVE — suite 369→393, PR #86
ready.** A 13-finding code review closed in full, then a four-angle `/simplify` pass, then the
acceptance re-run against the *real* pinned evidence. **Three design forks were escalated to the
decision register rather than settled inside fix commits (P4-D8/D9/D10; D11 deferred):**
`judge_verdict` is now the **MIN** of the criteria, not their mean — a conjunction has no average,
and the mean reported **4** on the T-119 leak while `passed` correctly withheld; the passing cut
moved **into the rubric** as a per-criterion `passing_score: 4`, which **closes the plan's own
unresolved calibration note** (a leak scoring 3 used to pass) and changed **zero prompt bytes**, so
the acceptance held without re-measurement; and `weight` was **deleted** from `oficina-edit.yaml`,
because no weighting can make an average agree with an AND. **Live acceptance is now a durable
harness** (`make accept-p4`) — A1/A2 replay the pinned runs (`refs/oficina/<run_id>`, T-118 R-D2
paying for itself a fourth time) and A5 drives a real end-to-end run; it had been authored ad hoc
twice and reconstructed from scratch both times. **`worker.py` was half other people's code:**
`transport.py` (the ONE T-95 per-call transport, three callers) and `report.py` (the
`Delivered`-payload bounds, which had held on only ONE of three terminals) split out, and `loop.py`
no longer imports from `worker.py` at all. Also one call-time `repo_root()` (`LLM_REPO_ROOT` was
honoured by 1 of 4 resolvers), `errors.py` given ownership of the `whose` vocabulary, and the event
phase-registry pinned by a test. **Calibration worth carrying: five findings identified their
MECHANISM correctly and got their MAGNITUDE wrong** — "tens of seconds" measured 2.4–3.1 s, "tens
of ms" measured 0.37 ms, and a latin-1 fix hardened a function on a path the failure never reached
because assembly read the same files strictly first. Mechanism is derivable by reading; magnitude
and reachability are not.

Session 133 (2026-07-29): **PR #86 merged; judge PAYLOAD fixed — T-129 + T-130 closed** (PR #87,
suite 393→408, `make accept-p4` green). Prompt made prefix-cacheable (second-criterion eval
−79–85%, verdicts unchanged); a rubric declares **`applies_to`** and greenfield has its own ladder
(9 rubrics). Detail: `docs/vision/coding-delegate/.memories/KNOWLEDGE.md` § "The judge's payload"
and `evaluator/.memories/KNOWLEDGE.md` § "One Ladder Per Run Mode". Carried lessons: **a check that
can only pass teaches nothing** (tightening A5 exposed a flaw in A5's own fixture), and **T-122's
sweep measures half the envelope** — `loop.py` fails the window wall at 16K *and* a throughput wall
at 32K. New **T-131** (`timeout_s` is per-attempt; `_cold_start_grace` doubles it).

Session 137 (2026-08-18): **P3-T0's benchmark half BUILT + MEASURED — symbol-addressed editing
costs 43 output tokens FLAT** against whole-file's 120/216/479 by size bucket, **both arms 100%
correct** (24 generations, `my-python-q25c14-16k`). Address fidelity **12/12** unique; the
design-killing degeneration case **0/12**. Shipped: dotted `find_units`/`resolve_unit`/`apply_unit`
beside a frozen `locate_function`, a class-bearing corpus, a 4th benchmark arm, **67 tests**.
**Four findings the plan lacked** — the **~10.9% unaddressable-by-construction bound** (the
`ref:unit-addressing-census` complement nobody had read: imports and the module docstring have
no dotted address at all, bounding what P3-D1(B) can cover) *(s139: this line said
"imports/constants" and the **constants were wrong** — the census counts `assign` as NAMED. See
the s139 entry: it is the largest class and it is a resolver gap, not a construction bound.)*; **the harness must own indentation**;
the synthetic corpus had **no classes**, making criterion 2 structurally unmeasurable; and the plan
named **one vehicle for two questions**. **Corrected a load-bearing invariant: "16K is VRAM-fit" is
FALSE on this host** — 9.31 GiB resident / **1.76 GiB on CPU** with the card deliberately quiet.
*(s139: the load event stands, the INFERENCE from it does not — 49 logged calls on that model
run min 5.4 / median 14.6 / max 24.6 tok/s, so "13–21 never reachable" is false; the split is
load-time-stale and whether those calls were offloaded is UNMEASURED.)* **Two of my own claims
were wrong and are retracted in place:** ~2–3 tok/s was really ≥5.1, and "8 ref keys break on clone"
was false — they resolve via a tracked duplicate, and `ref-lookup.sh --paths` emits one line per KEY
so it structurally cannot show two definitions. `check-ref-integrity.py` had it right inside a
**39-error backlog nobody reads**. **`benchmarks/results/` is now tracked** (170 files, +1 MB) on the
provenance argument. New **T-136** (67 benchmark tests run in no suite). Criterion 3 (real file, via
oficina) and criterion 5 remain unrun.

Session 138 (2026-08-18): **T-136 closed — ONE test command for the whole repo.** `make test` at the
root runs **894 tests across SIX suites** (mcp-server 416 · overlays 296 · hf-space 68 · benchmarks 67 ·
hooks 26 · personas 21); each target delegates to a `run-tests.sh` under its own area. **The old
headline `416` was 47% of the repo** — the filing understated it sixfold. **Three instances of one
pattern, the third mine:** `overlays/Makefile` claimed "196 tests total" against 296 (so counts were
*deleted* from help text, not corrected — the run reports them); and the aggregator's own first draft
listed THREE suites because it enumerated **Makefiles** rather than **test runners**. **Both defects in
my instrument surfaced only via the negative control**, never the green run. **T-138 filed:** 53 of 62
tracked `.sh` files are `100644` — `Permission denied` on any clone on a real filesystem, including
`resume.sh` and all 8 benchmark wrappers. PR #90 open. No P3 work.

Session 139 (2026-08-19): **T-137 CLOSED — and its PREMISE WAS FALSE, which is the finding.**
It claimed `calls.jsonl` lacked `eval_duration` and named `client.py`; measured **738/738 records
carry `eval_duration_ms`**, added session 32 (`8666c0ea`) — and `mcp-server/.memories/KNOWLEDGE.md`
**had listed it in the schema the whole time**. Implementing it as filed would have shipped, gone
green, and changed nothing. **The real silence was a SECOND Ollama client:** `benchmarks/lib/`
imports `ollama_chat` from `personas/lib/ollama_client.py`, which dropped every timing but
`total_duration` and **logs nothing at all** — s137's 24 generations are in `calls.jsonl` **zero**
times. Enumerating by the defining property (`grep -rln 'api/chat\|api/generate'`) found **seven**
call sites, not two, and the two ad-hoc scripts (`decomposed-run.py`, `ollama-probe.py`) had it
right — **the shared library was narrower than the scripts bypassing it.** Fixed both seams
(+`load_duration_ms`, T-131's discriminator); suite **894→913**. **A load-bearing invariant walked
back — the INFERENCE, not the measurement:** s137's 9.31 GiB / 1.76 GiB load event stands, but
"13–21 tok/s never reachable, every run pays partial offload" does not — 49 logged calls on that
model run **5.4 / 14.6 / 24.6** (min/med/max); the split is load-time-stale and whether those calls
were offloaded is **UNMEASURED**. Corrected in 5 live consumers found by grep, not by counting.
Then **P3-T0 criterion 5a MEASURED (24 gens, 2 runs): (B) cannot ship on
`replace_unit` alone** — the coder never added a correct top-level import, symbol-addressed
**4/12 and 6/12** vs whole-file **12/12 twice**, `avoided_the_module` **0/24**. Criteria 1/2/4
clean and tokens flat (47 vs 171), so it is a **coverage bound, not an addressing failure**.
The predicted function-local import is the BENIGN half (10/14 pass — the silent case); the
unpredicted half never runs. **The plan's refusal fallback does not exist — the model never
refuses**, so detection is the harness's job (first principle 1). **Then 5b MEASURED (486 real
edits, durable instrument + 13 tests): 23–48% of real edits touch something `replace_unit`
cannot address** — not a rare fallback. **The dominant class is the module CONSTANT, not the
import** (30.4% vs 17.4% in oficina's source) — and a constant **has a name**, so that slice is
a **resolver gap** (`KINDS` omits assignments), not the "unaddressable by construction" bound
the census recorded. A fourth gap surfaced that the plan never named: **adding a new top-level
unit** (~17%). **The negative control caught
a defect in my own new test** (it asserted an unreachable line and
passed both ways). No P3 work. *(T-132 compaction now FOUR sessions behind — this file is ~175
lines against its stated 30.)*

Session 140 (2026-08-20): **P3-D1 FROZEN on (B) — and the magnitude was corrected AT the freeze.**
Open since s134, rewritten twice, re-grounded once; it blocked the whole P3 register. Decided on
criteria 1 (12/12), 2 (0/12 — the design-killing case), 4 (0/12), 43 tokens flat, 5a and 5b.
**Vocabulary reconciled to FOUR operations** — the entry said `ensure_import`/`remove_import`/
`replace_module_docstring` *"close the entire non-def/class residue"*, which is **true of
STRUCTURE and false of EDITS**: the census enumerated what a file CONTAINS, 5b measured what
edits DO, and an edit can ADD a unit the census never saw. **Static coverage ≠ edit coverage.**
**The 30.4% was an upper bound.** It counts constants *added OR changed*; only *changed* ones
have a span to replace. Measured (487 edits, durable cuts in `run-census-report.sh`):
**CONVERT 17.4%**, so *"cheapest first and largest first are the same thing"* is **FALSE** — the
resolver extension TIES imports alone, while `insert_top_level` (imports + added constants +
docstrings) is strictly larger. All six of s139's published rows REPRODUCE (four exact), so the
split is additive. **Remedy 2 BUILT + MEASURED LIVE:** constants addressable
(`Constant`/`ClassConstant`; `shared_binding` refuses `A, B = 1, 2`), **12/12 fidelity, 0/12
degeneration, 30 output tokens FLAT vs whole-file 84/176/352**. **"Who chooses" lifted to a new
P3-D10** (its s136 re-argument moved verbatim — a thinner second copy is how this plan's criteria
drifted before). **Criterion 3 reclassified probe→BUILD** and attached as D1's *acceptance
condition* (P4-D2 pattern) — it cannot gate what it depends on. **EVERY defect came from a
mutation or a reproduction check, none from a green run** — including two instrument traps that
pass silently: a prompt that hardcoded a vocabulary the code owns (so the new capability was
unreachable by the model) and `body_units` counting def/class types (12 correct answers reported
as fragments). **The plan's predicted `_UNIT_NODES` was written, measured redundant, DELETED** —
it blocked nothing the dispatch did not and made the rule untestable. Suite 955→**1009**. PR #94.
*(T-132 now FIVE sessions behind; `benchmarks/.memories/QUICK.md` is 69 lines against its own 30.)*

Session 148 (2026-12-08): **Session-arcs: T-154 (a)(b)(c) closed and step 2.1 BUILT** on
`feat/session-arcs`. `st-arc close` / `bind` make the handoff's moved-on check, which now reads ONE
file per ref (1.4 s → 0.27 s on 34 refs) from a shared `arcs/elsewhere.py`. **AB-D24 (user):** a
ref left behind by a rebase or squash-merge is not news — the record's TEXT decides what a commit id
cannot; an undo (bind away and back) still refuses. Measured first on a scratch repo for the user's
two rebase habits: only land-by-rebase-then-bind fired the false alarm. **`st-resume <arc>`** in
three slices: from the working tree, from the arc's own branch (`git show`, the self-consistent
ref), and an opening line saying where the checkout stands. **Step 2.2 too:** two new resume step
kinds, `arcs` (open arcs with git-derived state) and `recent_sessions`; the shared ref scan went
1.5 s → 0.3 s by batching every ref's tree. Overlays suite 1590 → **1670**; mutation table 472 →
**539**, all caught. **Carried:** twice a test added to an existing file reddened older
mutation rows that had not been re-derived; and three new suites passed on their first run, so each
was shown red against the previous engine (`git archive HEAD` on `PYTHONPATH`) before it was
trusted. Next: step 2.3 (resume.yaml v2, local coder) and 2.4 (the watch list). *(T-132 compaction still owed.)*

After session 148 (2026-12-08; its number is the next handoff's to mint): **Session-arcs step 2.3 BUILT** on `feat/session-arcs` — the two bash
`run:` steps of resume.yaml are step kinds: `open_tasks` (takes a `role:`; an append role counts its
block, a checkoff role its whole file) and `ref_keys` (ref blocks of git-tracked markdown, an opening
marker alone on its line). Four user rulings first, each measured on the five repos: role-taking
count shipped on the block, native tracked count, **no schema bump**, and the shipped
`files/resume.yaml` **waits for 5.4**. **"222 ref keys" was never 222** — an empty key, two example
keys from prose, two keys in gitignored files; the new number is 217, and the package's own
"marker anywhere in a line" rule would have said 224. **The local coder:** a whole-file oficina
run failed (verdict 0) by BREAKING the module docstring's opening quotes in both iterations, so the
loop never reached a test; asking for the part of the file below the frozen header passed 90/90
(verdict 1). Session-tracking package suite 1670 → **1802**; 34 new mutation rows, all caught as predicted. llm's
summary went from 7–12 s to under 2 s with the two kinds in a scratch config. **Step 2.4 BUILT
(2026-12-09) with NO engine code** — measured first: a watch list is two register roles and two
`region` steps, everything else was built by 1.2–2.1; delivered as a scenario test
(`tests/test_watch_list.py`, rows WL1–WL7). User ruling: an arc's handoff writes the arc's own
list, the shared one changes only for what concerns every arc — llm's single list had stopped
being a selection (59 of 76 open tasks, rewritten at 10 of 13 handoffs). **The Phase 2 Exit's
numbers are stale** (25 guide rows, not 23; a 95 KB summary, not 69 KB) and it needs a scratch
schema-2 rendition of llm. Next: the Exit, on the user's go-ahead. *(T-132 compaction still owed.)*

Session 150 (2026-12-09): **Session-arcs — the Phase 2 Exit RUN; Phase 2 is built.** T-159 ruled by
the user, row by row: the reading guide is **27 rows over four homes** (the P3 arc, the session-arcs
arc, the developing-rows inside each, shared) — October's 23 all carried, the s143 row shared,
"Session arcs — build v12" split in three. The counts went into the plan before any run, then were
met in `st-resume`'s OUTPUT on a scratch schema-2 rendition of llm: **P3 25, session-arcs 18, any
other arc 16, no arc 16**, the same from each arc's branch and from `main`; 53–60 KB against 96,808
bytes, on stand-ins the plan lists. Delivered as a kept tool, `overlays/scripts/split-dryrun.sh
--split docs/plans/session-arcs-split.yaml`, which **refuses a guide row with no ruled home** — run
it after any change to the guide's rows. The run's first finding was built the same day: **under an
arc `log_next` shows the arc's Next region**, named by the step's `role:` (an arc's entry holds no
Next). Package suite 1810 → **1868**; mutation table 580 → **594**, all caught. **Carried:** a
subagent's count is a claim — both builds were re-derived by the main session, the second from the
working tree alone because a safeguard stopped that subagent before it reported; and a brief that
sends a subagent to `generate_code` names `model=` and sizes the call (Python routes to the 8B by
default: verdicts 1 / 0 / 0, then 0 and 2 on the 14B with one function asked).
Next: Phase 3 (the external store), on the user's go-ahead. *(T-132 compaction still owed.)*

Session 151 (2026-12-09): **Session-arcs — Phase 3 BEGUN: `st-tracking init --external` (step 3.1) and
the handoff against an external store (step 3.4 slice A) BUILT** on `feat/session-arcs`. Measured
first: with a tracking root outside the project `st-handoff` and `st-arc` refused, `st-resume`
crashed, and ONE git object was doing two jobs — project questions and store actions. **AB-D25
(user, four rulings):** a new row 3.4 and the order 3.1 → 3.4 → 3.2 → 3.3; run directories in the
clone's git folder; the conflict-copy check for every schema-2 repository; `init` creates or adopts
and takes a flag for the rest. **Both reviews found one hazard through two doors:** `init` adopted
another repository's linked work tree — a fresh history was committed INTO it, reproduced — and a
pointer set by hand at one was accepted by the handoff. Both are refused now, by structure
(`store/ownership.py`). Package suite 1868 → **2005**; mutation table 594 → **670**, all caught,
both re-run by the main session. **Carried:** a brief that LISTS the convention documents binds
nobody — the user corrected a subagent mid-task, then asked; a brief now STATES the rules and the
report answers them. **Session-tracking's tests adopt the executable-spec style** (user ruling; new
files first). **Nothing is deleted** — the user rejected a command containing `rm -rf ./*`; scratch
work takes a fresh `mktemp -d`. Next: slice B (`st-arc`), its brief written under
`.claude/local/session-arcs-phase3/briefs/`; then slice C (`st-resume`), 3.2, 3.3, the Exit. A
proposed row 4.7 (a new store's starter register) awaits a ruling. *(T-132 compaction still owed.)*

Session 152 (2026-12-10): **Session-arcs — step 3.4 slice B BUILT: `st-arc` runs against an external
store**, reviewed twice, on `feat/session-arcs`. Two git adapters in `lifecycle.Checkout` (the
project's: branches, worktrees, `last_handoff_head`; the store's: the commit and its undo);
`keys.refs_hold_arcs(roots)` is the one answer to "can a ref hold an arc". **45/45 mutation rows had
said nothing about eight defects an unanchored reviewer then found** — told not to read the
builder's report, and made to reproduce every claim in a scratch copy; a second review found four
more verdicts that checked less than their names said. The table catches the drift someone wrote a
row for; a reviewer catches what nobody did. Package suite 2005 → **2063**; mutation table 670 →
**740**, all caught, run whole three times by the main session. Filed from the reviews: T-173 to
T-180 — **T-177 first** (an inherited `GIT_DIR` sends the store's git to the PROJECT). **Carried:**
reviewing a frozen snapshot let the fixes and the review run without touching each other; the
five-agent reconnaissance for slice C cost more than the build — give the measuring to one agent;
workflow agents inherit the session's model and effort unless each call pins them. Next: slice C
(`st-resume`), its brief and reconnaissance written, on the user's go-ahead.
*(T-132 compaction still owed.)*

Session 153 (2026-12-10): **Session-arcs — step 3.4 slice C BUILT: `st-resume` runs against an external
store; row 3.4 is built**, on `feat/session-arcs`. Whether a ref can hold an arc is asked ONCE per
schema-2 summary (`keys.refs_hold_arcs`, in `resume/cli`) and carried to three readers; under an
external root the arcs and their entries come from the store's folder alone and git is asked nothing
about a store path. In-repo nothing moved: 24 of 24 schema-2 commands and all five repositories
byte-identical against the previous engine. **Reviewed by three reviewers who had not read the
builder's report, every finding re-run by a second agent: no defect in what ships, and eight verdicts
or sentences that claimed more than they checked** — all closed. The one worth carrying: **a
forced-answer control reaches only the readers BEFORE the first crash**, so a second, path-derived
definition survived 29 of 29 tests until the MIRROR control (the opposite answer forced where nothing
crashes) was added. Package suite 2063 → **2097**; mutation table 740 → **766**, all caught, run
whole by the main session. **Two choices are Claude's and not ruled:** zero commits ahead prints
"0 ahead of origin/main", never "merged", under an external root; and a configured in-repo root seen
from a linked work tree — which `st-resume` now answers as a store where the old engine crashed —
is left to step 3.2 (T-185: **a case on a "not this slice" list is excused only while it fails the
same way**). **Kept measuring tools** under `.claude/local/session-arcs-phase3/tools/` (the
five-repository comparison, an in-repo schema-2 replay, an external-world maker): written by one
agent, attacked by another in two rounds, about 1.3M subagent tokens — more than twice the build
(0.5M); the session's subagents used about 4M in all. Filed: T-181 to T-189 (four pre-existing
tracebacks or silent wrong outputs in `st-resume`, both layouts). **User, this session:** Fable
subagents are allowed again; every brief names the files to read (`.memories`, the convention
documents) and its report carries memory suggestions, which the main session judges and applies.
Next: step 3.2 — what is left of it is the usable-store check in `st-resume` — on the user's
go-ahead; then 3.3, the Exit (T-177 before it). *(T-132 compaction still owed.)*

Session 154 (2026-12-11): **Session-arcs — step 3.2 BUILT, reviewed and fixed, and T-190 BUILT with it
(not yet reviewed)**, on `feat/session-arcs`. `st-resume` now asks the store check the writers refuse
with (`store.usable.store_finding`, once per command): the four kinds with nothing to read are refused
in the store's own sentence, an in-repo root seen from a linked work tree (T-185) in its own, the eight
other kinds print the summary under ONE `! a handoff would be refused here — …` line, and `--region`
refuses every finding. **AB-D27 — the user ruled every choice, each from a measured table** (20 states,
measured first by a kept probe). The review — four unanchored lenses on a frozen snapshot, every finding
reproduced on both engines, then a completeness critic — gave 32 findings; the step's own (among them a
chain that RAISES where the previous engine answered) were closed in a fix round, each closure re-run by
the main session against the reviewers' own reproductions. The user then ruled **T-190 fixed everywhere
before the commit**: every command's project is its work tree's top, and a path is compared by identity,
not spelling — measured first, and the measurement showed that identity at the root checks ALONE would
have turned warnings into tracebacks. Package suite 2097 → **2223**; mutation table 766 → 808 rows (the
whole table last ran on 3.2 as built, 781/781 — a whole run is owed). **Carried:** a first builder was
stopped by a safeguards flag (`reasoning_extraction`; trigger unknown) — every brief now forbids opening
session transcripts or agent logs, and a workflow no longer resumes a dead agent on its own; Fable hit
its usage limit (resets 2026-12-14), so the day ran on Opus. Filed: T-190 (built), T-191, T-192, T-193.
Next: T-193, then T-190's review and the whole mutation table; then step 3.3, the wording slice (T-175,
its own), and the Exit (T-177 before it). *(T-132 compaction still owed.)*

Session 155 (2026-12-12): **Session-arcs — T-193 done, T-190 REVIEWED (five defects of the change, none
fixed yet), T-177 ruled "all of it, now" and NOT started.** Three unanchored reviewers on a frozen
snapshot; every defect re-run by the main session on both engines. **The worst is live in all five
repositories:** since T-190 an inherited `GIT_WORK_TREE` overrides `--repo-root`, so a handoff run inside
another repository's `git rebase --exec` is committed THERE and answers `committed` — **do not hand off
from inside one until T-177 is built.** The others need an unusual spelling or folder name (T-194,
T-195). Why 17 of 17 mutation rows said nothing: the tests re-spelled only the folders ABOVE the project.
T-193: each letter-case test removes the one folder it made (the user's exception to "delete nothing").
Step 3.3 measured, not ruled: the conflict-copy rule matches none of about 740 names ever kept under
`.claude/` in the five repositories; it needs a separator after the stem. **The builder of the fixes was
stopped by a safeguards flag before it wrote anything** (the second in two days; the cause is unknown;
the user sent feedback) — it was not relaunched, and how to build them is the user's choice. The contract
is written: `.claude/local/session-arcs-phase3/briefs/T-177-T-190-fix.md`. Package suite 2223 → **2224**.
Filed: T-194 to T-199. Next: T-177, then T-194 to T-196, the whole mutation table, then 3.3's open
choices. *(T-132 compaction still owed.)*

Session 156 (2026-12-12): **Session-arcs — T-177 FIXED, step 3.3 BUILT and live (AB-D28), T-201 built, T-200's
structural half built (this line said "pushed"; it was not — `origin` still held session 154's commit `4d35c32` on 2026-12-12).** **T-177:** every process the engine starts runs without the variables that name
a repository (`gitenv.git_environment`), so a handoff from inside `git rebase --exec` is safe again. Its builder
was stopped by a safety classifier while writing the TESTS (the third; `src/` was done): the user ruled to land
it without them — T-200 keeps the behaviour tests, how they get written is theirs to decide. **Step 3.3:** a sync
tool's conflicted copy (`context-LAPTOP.md`) refuses a handoff that uses the file, warns otherwise; five rulings,
the fifth against a choice I had kept without saying so (a ticked task CAN edit another arc's file). Built in a
scratch COPY, never in the live checkout, then landed file by file — reviewed by three agents who had not read
the builder's report (27 findings, 25 reproduced), fixed, every finding re-run, the fixes reviewed again. **Both
proposed fixes for one defect were wrong, shown by measuring first:** `git ls-files --others` misses a real copy
under a folder spelled in another letter case. 11 agents, none stopped, about 2.7M subagent tokens. Package suite
2224 → **2481**; mutation table 808 → **928** rows, none stale; the WHOLE table is still owed. Next: the T-190
fixes (T-194 to T-196; the brief is written, the user was asked and had not said), then the whole table, the
wording slice (T-175), the Exit. *(T-132 compaction still owed.)*

The same day, a second conversation (one handoff covers both): **T-194's planned fix was measured WRONG before it was
built** — git needs the spelling its INDEX holds, not the disk's (AB-D29: on a disk that ignores letter case the
adapter always asks git, once); its builder was then stopped by a safety classifier at its second step (the fourth
stop) and **the user parked T-194 and T-195**. **T-196's test half landed** (the identity tests' "the world is as it
was" also asks git's index; suite 2481 → **2494**). **The whole mutation table ran at last: 927/928** — XR25, broken
since T-190 by an import that left the mutated file, is mended. **The wording slice (T-175) was ruled — AB-D30, twelve
rewordings and item 2b, all approved — and BUILT by a Fable subagent, but NOT LANDED:** the candidate waits in
`/mnt/i/workspaces/tmp/st-190f.TeWqiN/cand` for the rest of its whole-table run and its review (T-175 lists the steps).
**Carried:** measure a planned fix before briefing a builder on it (the brief's central rule was false); a probe is an
instrument only once two runs of ONE engine print the same; a builder's "awaiting a ruling" piece goes in a file of
its own. Next: land the wording slice; then the Exit still waits on T-194 and T-195.

Session 157 (2026-12-12 → 2026-12-13): **Session-arcs — the wording slice (T-175; AB-D30) LANDED** (`0a04d92`), on
`feat/session-arcs`. The session began with the usage limit nearly spent: the rows the candidate's mutation table
lacked ran overnight as a CPU job, and the rest waited for the reset. The whole table: 970/970 on the frozen
candidate, **972/972** on the candidate with item 2b; suite 2494 → **2536** in the checkout. **Reviewed by two
reviewers who had not read the builder's report, split by QUESTION** (the open leads of a reviewer the wrap-up had
cut off; every printed sentence against the approved text), each with a verifier: **no defect**, and three one-line
drifts of the new code that no test reddens — the table catches the drift someone wrote a row for, again. **Two
user rulings:** `--region`'s lead-in stays on the T-185 refusal (a fourth in-repo change the approval had not
shown), and the slice lands WITHOUT the three pins (T-205) — their builder was stopped by a safety classifier at its
first Write, the fifth stop, right after a "no verdict" from the permission check; it was not relaunched. Landed in
ONE step, by a script that refuses unless the checkout is clean and exactly the predicted number of files differ.
**Carried:** ask for a ruling before the long run it could invalidate; when a sentence moves, grep the kept tools
for its words (`unusable-store-probe.sh` matched a phrase and failed on the new engine — mended); tests a review
adds go in a new file with rows of their own. Filed: T-202 to T-205. Next: the user's decisions on how the owed
tests and fixes get built (T-198, T-205), the two readings of T-204, then the Exit. *(T-132 compaction still owed.)*

Session 158 (2026-12-13): **Session-arcs — T-205's pins LANDED** (`467c395`), on `feat/session-arcs`. A sixth
builder was stopped (an Opus workflow agent, as it issued its second local-coder call; no category) with one test
body of seven written. **The user ruled that the main session finishes them — with a handoff payload written first
and NOT run**, since the documentation says of two kinds of stop that the same conversation content triggers them
again (`.claude/local/handoff-draft-s158/`: an assembler over `st-resume --region`, each edit matched exactly once).
`tests/test_wording_pins.py` — 32 cases over five stories, each in both layouts; it imports nothing of the package,
so the engine before the slice runs it (12 red, 20 green, as predicted) — and rows WP1–WP17, 17/17. Package suite
2536 → **2568**; mutation table 972 → **989** rows, none stale — **the whole table did not run** (no `src/` changed;
the 972 older rows equal row for row). **Two read-only Opus reviewers ran to their end.** The first found one more
unpinned site; the second, told to ENUMERATE every call that prints a place or the note (18), one more and a false
docstring of mine; each was closed the same hour, the closure being the reviewer's own drift as a row. **Carried:**
a review that samples finds one more site each round — set the stop rule on a closed, enumerated set; a contract
written before a landing is cut again before it is sent; an answer the user gave before a stop was known is asked
again after it. **Four rulings:** T-194 and T-195 UNPARKED (not started; the contract cut again:
`briefs/T-190-fixes-build-3.md`), T-200 left open, T-204 closed as it is. Next: T-194, T-195 and T-196's code
half — who builds them after six stops is worth asking again — then the whole table, then the Exit.
*(T-132 compaction still owed.)*

Sessions 159–161 (2026-12-13 → 2026-12-15): **Session-arcs — T-194 to T-196 LANDED (`d931bc9`; AB-D31), then the Phase 3
Exit measured, ruled (AB-D32), tested and LANDED (`4c00c1d`): Phase 3, the external store, is BUILT**, on
`feat/session-arcs`. **s159:** git is handed a letter-case pathspec, a ref is asked under both spellings, an arc is named by
its folder. **s160:** the Exit's four clauses run as ONE sequence on three disk layouts; they hold, and the sequence found the
one command never given the store check, `st-harvest --arc`; a network drop then cut off two agents. **s161:** their work was
finished by fresh agents on the same contracts plus a short addendum, the partial outputs given as leads. The change to
`handoff/harvest.py` was reviewed with no defect (43 store states, both engines); `tests/test_store_exit.py` (63 tests, six
worlds each built once) was reviewed by three agents split by question, a verifier each, and a critic who ran the proposed
mends TOGETHER. Package suite **2768** (a copy; 23 skipped); mutation table **1097 of 1097**; the five repositories identical.
**Carried:** every real finding of the day was in the new TESTS, not the engine — a verdict that snapshots two folders and
says "nothing was written", an answer taken from another command's words, a last step nothing follows; a checker's required
changes are read WHOLE (a truncated notice hid the list, and I had acted on its first item); the old rows ran while the new
tests were still changing, and stayed valid because `src/` did not move. **User, 2026-12-15:** subagents on Opus or Sonnet,
not Fable; scoped, told what to read; their `.memories` suggestions judged by the main session. Next: Phase 4 (install and
harnesses) on the user's go-ahead, T-171 first; row 4.7 awaits a ruling. *(T-132 compaction still owed.)*

Session 162 (2026-12-15 → 2026-12-16): **Session-arcs — T-171 LANDED (`f573b5d`; AB-D26, AB-D33), the first slice of Phase 4: with no
setting a checkout finds its own `.tracking/`** when it holds a register, else `.claude/`, on `feat/session-arcs`. The five
repositories hold none and did not move. Measured by two Opus agents apart (one ran every command in 24 worlds, one read the
code: they named the same hole), ruled by the user from the tables (six rulings), built by one agent, reviewed by seven. **The
mends' builder was stopped by a safety classifier (the eighth stop, right after a "no verdict" on an Edit of its own scratch
file)**; the user chose that the main session makes them, the handoff payload written first and not run; a read-only checker
then found one real defect in the mends. Package suite **2908** (a copy; 23 skipped); mutation table **1152 of 1152**, whole,
after the last change of `src/`. **Carried:** run the suite and the whole table on a CRUDE version before the contract is
written — it names the fixtures that move, at no token cost; whoever makes the mends does not clear them; a test that expects
an exception can go on passing for another cause of the same type, and only the whole table saw it; an UNCOMMITTED register
makes `.tracking/` the root only in the checkout that holds it, with no warning elsewhere — step 5.2 commits it with the files.
T-161 closed; row 4.7 ruled (`init` seeds a store it creates); T-221 and T-222 filed. Next: step 4.1 on the user's go-ahead.
*(T-132 compaction still owed.)*

Session 163 (2026-12-16): **Session-arcs — row 4.7 LANDED (`ced3eb5`): a tracking store `init` creates starts with its register,
`resume.yaml`, `context.md` and `tasks.md`;** with it T-216 and T-183. Suite **2952** (a copy; 23 skipped); mutation table **1180 of
1180**. **Step 4.1 measured and ruled (AB-D34, five rulings):** `st-tracking install` will do the installing for both profiles and the
overlay installer will call it — the user's question, better than Claude's proposal; the rules files say which harnesses. Run today in a
repository on `.tracking/`, the overlay installer writes five v11 files into `.claude/` and its own check then turns green: do not. The
first slice is BUILT in a scratch copy, not reviewed, not landed (patch under `.claude/local/session-arcs-phase3/candidates/`). **Raised by
the user:** the other repositories hold lines of work already open, some stopped with no handoff — to be ruled before step 5.2 (plan, Phase
5). **Carried:** a mend is judged by the NEXT command (`git add --force` made one pass and the next fail); an enumerated review (38
decisions, one drift each) found what a sampled one would not; the rules every agent works under live in one file, `briefs/4-rules.md`.
Next: the review of that slice. *(T-132 compaction still owed.)*

Session 164 (2026-12-16 → 2026-12-17): **Session-arcs — `st-tracking install` LANDED (`5fbd461`; steps 4.1 + 4.6, slice M1; AB-D35)**, on
`feat/session-arcs`. **Do not run it on a real project before steps 4.2 and 4.3: the rules text and the `session-resume` skill it places are
stand-ins.** Suite **3226** (a copy; 23 skipped); mutation table **1372 of 1372**. Reviewed by three agents split by question with a verifier
each, mended, checked by four and a verifier, mended, checked by two: three serious defects and about twenty smaller ones, most from one
cause — the command checked the files it WROTE, while what counts is what a harness READS (`install/reads.py` is now the one answer).
**Two user rulings:** a `CLAUDE.md` it makes beside an `AGENTS.md` starts with `@AGENTS.md` (else Claude Code stops reading the user's own file);
another branch that holds a register refuses the install, the remedy a merge. **Steps 4.2 and 4.3 measured** — today's handoff skill holds word for
word in 14 of 59 statements across the four layouts — and **three rulings are open** in `.claude/local/session-arcs-phase3/4.2-proposal.md`:
`st-handoff --draft`; the two working rules out of the packaged text; resuming only when asked. **T-208's cause is `ref-lookup.sh` itself**
(`ref-lookup.sh current-status` answers from a review report; not mended). **Carried:** a probe needs an arm that must say the opposite; a list called
closed is a claim; what a tool prints as the remedy is run as printed. Next: the three rulings, then slice M2 (the overlay installer calls the
command). *(T-132 compaction still owed.)*

Session 166 (2026-12-21 → 2026-12-22): **Session-arcs — step 4.2's ENGINE SLICE LANDED (`5869561`; AB-D36, AB-D37, AB-D39):
`st-handoff --draft`, most of T-227, `st-resume --out`, one "not tracked" sentence**, on `feat/session-arcs`. Part 1 of the review's mends
had been cut off by the machine's shutdown (not a stop — `journalctl --list-boots`); the rest went: three checkers and their verifiers
(30 findings, all reproduced), K1 held (`--draft` over the five repositories' real text: 15 worlds, 105 one-region edits, right), then
three more mend rounds, each checked by agents who had not read the builder's report. **Two test builders were stopped by safeguards**
(the ninth and tenth stops; `reasoning_extraction`) — not relaunched; their tests are a task before 5.2. The seven agents after them,
told not to call the advisor, ran through. **AB-D39 (user):** `init --external` refuses only when ANOTHER WORK TREE of a clone with no
pointer yet tracks in-repo — the scan of every branch was rejected as more than the risk deserves (the user: "is this overengineering?";
it ran in 0.5–8 s, but moving the installer's function under the store, its tests and one leftover branch blocking a deliberate move
were the cost). Suite **3531** passed, 23 skipped; mutation table **1525 of 1525**, after the last change of `src/`; schema 1 identical in
five repositories against a two-run and two changed-engine controls, but for argparse's text and traceback line numbers. **Carried:** a
whole table runs only after the LAST change of `src/` — a run of 599 rows on the copy before was stopped and restarted; a queue of one
job per row and per test file, slowest first, ran 1525 rows in 86 minutes. Next: step 4.2's two texts (the skills), on the user's word.

Session 167 (2026-12-22 → 2026-12-23): **Session-arcs — steps 4.2 and 4.3 BUILT and pushed: the two skill texts (`67c8809`; AB-D40)
and the rules text (`b1fa62f`; AB-D41)**, on `feat/session-arcs`. Each draft was FOLLOWED as worded against the landed engine before
it was placed. The skills' drafts, by the main session in six scratch worlds: of 30 sentences 3 were false as worded (the stage needs
the `--arc` and `--amend` its draft was made with; a project file already in the index rides into the handoff's commit) and 5
incomplete or misleading. The rules draft, by three Opus agents — one RAN it, one READ the code, a third checked them against each
other: "written by `st-handoff`, not by hand" was false (eight other commands write below the tracking root), and **under the default
install the paragraph and the skills are read apart** — so the handoff skill gained its own "not tracked: say so and stop" (followed
literally, the refusal's advice had installed tracking in a repository nobody asked to track). A fourth agent built 4.3; none was
stopped. Suite 3531 passed, 23 skipped; mutation table 1524 of 1525 for 4.2 (XU12 drifted once under ten workers and was clean on
every re-run: T-235) and 1525 of 1525 for 4.3. **Carried:** a text is checked by following it, then in the other direction (what the
old text said that nothing says now); a stop rule told to the user binds when it fires, so it is asked for BEFORE the long run
(AB-D41 (4)); a crude suite run named the one fixture a grep had printed and I had read past; a fixture re-derived from a text is
tried under the partial drifts its test's name claims to catch, from both ends. **Do not run `st-tracking install` at user level on
this machine before 5.2** — it would replace the handoff skill llm hands off with. Next: the `--verify` part of slice M2, on the
user's word; then 5.1, 5.2. *(T-132 compaction still owed.)*

Session 168 (2026-12-23): **Session-arcs — slice M2's `--verify` part LANDED and pushed (`8b9fa67`; AB-D42): off the v11 layout the
overlay installer hands the checkout to `st-tracking install`; PR #95 open**, on `feat/session-arcs`. Measured first: two checkers existed —
the overlay's `--verify` (one register path, schema 1) and the package's `st-tracking install --check` (schema 2) — and where the package said
`checked` the overlay exited 1; the plan row asked the old check to "learn schema 2", which the package already did. Seven rulings; built by one
agent, reviewed by two split by question, mended, checked, two last mends checked again — none stopped. Installer suite 73 → **183**; the
package 3533 passed, 21 skipped; the seven real repositories' `--verify` unchanged. **Live now:** a NEW repository's overlay install is refused
and names `st-tracking install` — still not to be run at user level here before 5.2. **The cloud review** (`/code-review ultra`) refuses a
change over 8,000 changed lines and PR #95 is about 70,000, so two local source-only slices were built (`review-slice-a`, `-b`; the report and
the rebuild tool under `.claude/local/session-arcs-phase3/`); no run started, and the free runs are one-time. **Carried:** follow a printed
remedy as worded; a comparison arm made from the code under test pins the switch, not the past; an open set is closed at its source (the
register loader lets out six kinds of exception each caller must list); a finished agent resumed by a message does a small follow-up cheaply.
Next: the user's cloud review, then 5.1 on the user's word. *(T-132 compaction still owed.)*

Session 169 (2026-12-24): **Session-arcs — the cloud review of slice A run and triaged; its mends and T-232's ground A BUILT
in one scratch candidate, measured whole, NOT landed; T-224 ruled for llm (AB-D43)**, on `feat/session-arcs`. Seven findings, each
verified by RUNS on both engines before anything changed: U1 — the first schema-1 handoff of a repository whose archive folder holds
no file fails on a disk that ignores letter case (schema 1 had moved; no real repository meets it, and schema 2 makes no archive);
U3 — a pattern character in an arc's name reaches a sibling's files and can lose its edit; U4 — an inherited `GIT_LITERAL_PATHSPECS`
silences the key scan. **The user chose a NAME RULE for U3 over a literal path:** the path fix had needed three spellings, each with
a limit, and would have moved five existing tests, two of which pin the rule it gives up. Candidate: suite **3593** passed, 23
skipped; mutation table **1592 of 1592**; it lands with T-261 after an independent check. **AB-D43:** this build's arc is made at
5.2 by `st-arc adopt`, its key is `ARCS` — the rehearsal's key is refused by the key scan in llm — and no past session becomes an
entry; **that key is never written followed by a hyphen and a digit in a tracked file.** **Four safeguards stops in one evening**
(two builders, two read-only finders of a local review of slice B, which left 51 unverified candidates): no agent until the user
says. **Carried:** a review that only READ the code names the mechanism, a run finds how far it goes; predictions written before a
run made a design flaw cheap; run the stale-anchor scan before the long table run (the mend rewrote lines three older rows quote,
and 3,552 green tests said nothing); when stops come at that rate, end the running agents gracefully and launch nothing before
asking. Filed: T-261 to T-274. Next: the independent check, the landing, then 5.1 on the user's word. *(T-132 compaction still owed.)*

Session 170 (2026-12-24): **Session-arcs — the cloud review's mends LANDED after an independent check (`7b53b78`;
AB-D44), and T-232's ground B built and landed: 46 mutation rows (`3c56312`) and 21 tests in six new files (`8c2a9ba`);
the table holds 1659 rows**, on `feat/session-arcs`. One read-only checker cleared the mends (57 of 57 reproduction rows
as predicted, no defect) and found that the new name rule makes ONE old arc folder named with `*`, `?` or `[` stop every
`st-resume` summary — a task, not a gate on 5.2 (the user). **Two large builders of ground B were stopped by
safeguards; the same work cut SMALL then ran to its end fourteen times in a row** — four row builders, six test
builders, two checkers, two mends by message: one agent of about fifty tool calls at a time, a brief whole in itself
with a closed reading list, a fragment each, assembled and re-run by the main session. **The user: that finding is
important and is part of the context now — `docs/patterns/small-agent-delegation.md`
(`ref:patterns-small-agent-delegation`), which `CLAUDE.md` points at.** Size, one kind of work per agent and the narrow
reading changed together: which part matters is not isolated. **Carried:** a count printed beside an answer exposes a
broken instrument; rows from several agents are compared with the tree's in ONE process, every name with them; a
decision measured "unseen" is shown unseen again before its test is written (two of 24 had been closed that morning);
a model file passes on its habits; when a name rule tightens, run every READER over an old name. No cloud review of
slice B (the user): T-263's 51 candidates are verified locally. Filed: T-275 to T-281. Next: step 5.1 on the user's
word. *(T-132 compaction still owed.)*

Session 171 (2026-12-26 → 2026-12-28): **Session-arcs — step 5.1 DONE: pull request 95 merged (`70d6154`); then the
ten candidates of T-263 that llm's migration meets were RUN and checked — all ten reproduce, none gates step 5.2.**
Before the merge, read-only: the six suites at the tested commit, **4526 passed** (the package 3621 passed, 21
skipped); `src/` unchanged since the last whole table; `--verify` over seven repositories as on 2026-12-23. The merge
was bound to the tested commit and `master` held nothing the branch lacked, so what landed is what was tested. On
`chore/t263-candidates`: three cuts, each a small verifier and then a read-only checker through the Workflow tool (six
agents, none stopped, every row run again by the main session). **Silent or lasting:** a date-named file in a
`sessions/` folder makes the next entry number 2027 for good; a `checkoffs` without its brackets is dropped under
`committed`. Filed as T-282 to T-287; **the user: step 5.2 next, the mends ONE slice after it and before 5.4.** Seven
more candidates, marked by the review itself as pinned, told or ruled, were looked up: its notes hold. **Carried:** a
group label must not say more than the notes it sums up (mine said "ruled or pinned" of seven; the review had called
two ruled); the checker's question "what is the next command a person runs?" moved seven of ten
verdicts; findings are sorted by the ruling they need, not by severity; a pull request's description is a count with
no checker; the agent count is said BEFORE the launch (two were described, six ran). `overlays/scripts/split-dryrun.sh`
refuses since the digest of session 140 left the status region — to mend before 5.2. Next: step 5.2 on the user's
go-ahead. *(T-132 compaction still owed.)*

Migration (2026-12-29): **Session-arcs — step 5.2 DONE: llm runs on `.tracking/`, register schema 2**, on
`chore/migrate-llm-tracking` (its pull request is the user's to merge). `.tracking/context.md` and `tasks.md` are the shared files;
each line of work has `.tracking/arcs/<arc>/`; this build is arc `session-arcs` (`ARCS`). **A session now ends with
`st-handoff --draft --arc <arc>`** (the `session-handoff` skill) and resumes with `st-resume <arc> --out`; no digest is written by
hand any more, and this file takes only what every session needs. The other four repositories stay on v11 and hand off nothing until
5.4. Rehearsed whole, with 5.3, on a fresh clone by the scripts that made the change. **Carried:** a table that names items of a
rolling list breaks with no code change (T-288); a ruling's scope is quoted, not remembered (the user corrected one); the host's
clock steps back 1.8 s about every half minute, so a test that orders by seconds can fail on it. Next: 5.3, P3's arc, on the user's word.

## Repo Structure

```
llm/
  mcp-server/    # MCP bridge server (Python/FastMCP) — Claude Code ↔ Ollama
  personas/      # 59 model configs (51 active) across 14 base models
  evaluator/     # Two-phase evaluation framework (automated + LLM-as-judge)
  benchmarks/    # Multi-language code validation suite
  overlays/      # Portable scaffolding packages for cross-repo consistency
  modelfiles/    # Ollama Modelfile definitions
  ltg/           # LTG *instance* (corpus.yaml, config.yaml, index/, wrappers) — the ENGINE moved to sibling repo latent-topic-graph (T-33 split, session 107)
  docs/          # Research, patterns, portfolio, findings
```

## Key Rules

- **12GB VRAM budget** shapes every architecture decision (RTX 3060)
- **Bash wrappers over direct python3** — `./script.sh` form, whitelist-safe
- **ref-indexing convention** — `<!-- ref:KEY -->` blocks for runtime lookups; `ref-lookup.sh --paths` emits `KEY<TAB>relpath` map (`.claude/local/` excluded)
- **Local-first, frontier escalation** — try local models first, Claude for judgment
- **Verdict protocol** — 0/1/2 on every **judgeable** call: `generate_code`/`ask_ollama` per-call, oficina per-RUN via `run_result`. NOT summarize/translate/classify_text (narrowed T-105, session 125). Measured coverage **18.7%** (106/566), not 100%

## Deeper Memory -> KNOWLEDGE.md

- **VRAM Budget Constraints** — model tier limits, context window ceilings
- **Prompt Decomposition** — empirically validated 3-stage sweet spot
- **Cross-Repo Architecture** — 3 repos, one hardware platform, MCP integration layer
- **DPO Data Collection** — passive training data from verdict-labeled inference logs
- **Smart RAG Research** — content-linking retrieval cluster (7 sources, 5 philosophies); hub at `ref:smart-rag-research`. Converges chatbot Phase 3 + Layer 7 RAG into one substrate.
- **Latent Topic Graph (LTG)** — topic-level retrieval substrate; concept `ref:concept-latent-topic-graph` (concept + smart-rag lineage stay in this repo). **Engine split to sibling repo `latent-topic-graph` (T-33, session 107)** — Phases 0–5 complete there; **Phase 6 MCP server BUILT there and registered globally** (`mcp__ltg__retrieve_context`/`find_related`/`relate_files` → `latent-topic-graph/run-server.sh`). This repo keeps the instance at `ltg/` (**1,357 nodes / 190 files / 3,779 edges**, queried 2026-07-21). Split record: `docs/plans/ltg-repo-split.md` (`ref:ltg-split-frozen-decisions`). Engine plans/decisions/probes + their ref keys → sibling repo.
