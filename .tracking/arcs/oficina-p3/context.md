# oficina-p3

## status

<!-- arc:status -->
- **What this arc is:** oficina's Phase 3 — context and prompt assembly. Plan: `docs/plans/oficina-p3-context-assembly.md`; its register: P3-D1 and P3-D10 frozen, P3-D6 frozen and built, D2 to D5 and D7 to D9 open.
- **Built:** the probe (P3-T0), `Constant` addressing (remedy 2), and build step 1 — the locator in production (`oficina/units.py`). Steps 2 to 7 are in the plan's "Build steps" table ([ref:delegate-p3-build]).
- **Branch:** `feat/p3-d10-freeze`, with no pull request yet; earlier branches (#88, #89, #92, #94) are merged. Sessions 134 to 140 are in `.claude/archive/`.
<!-- /arc:status -->

## next

<!-- arc:next -->
- **Build step 2:** `_resolve_output_shape(assembly)` and its ledger event, AFTER the ceiling is hoisted above the resolvers (P3-D10's amendment). The discriminating test: a resolvable ceiling and an edit-mode assembly give the symbol-addressed shape; "whole_file when the ceiling is None" alone passes before and after.
- **Then steps 3 to 7:** the operation schema rendered from `KINDS`; parse and apply; harness-side detection with the whole-file fallback; criterion 3 live on `parser.py` and `intake.py` (with T-139); T-122's sweep again.
- **`make accept-p4` after any change of the prompt's layout** — `make test` cannot see it.
<!-- /arc:next -->

## reading-guide

<!-- arc:reading-guide -->
| Task | Read first | Ref keys / notes |
|------|-----------|-----------------|
| **P3-D1 is FROZEN — criterion 3 is what remains (this arc: `feat/p3-d10-freeze`)** | `docs/plans/oficina-p3-context-assembly.md` — the DECISION block at the top of P3-D1, then § RESULTS s140 ([ref:delegate-p3-probe]) | **(B), on FOUR operations**: `replace_unit` (built) · a `Constant` kind (**no new op** — built s140, measured 12/12 fidelity, 0/12 degeneration, **30 output tokens FLAT** vs whole-file 84/176/352) · `insert_top_level` · `insert_unit`. **Do NOT quote 30.4% as the resolver's share** — it counts constants *added OR changed* and only *changed* ones have a span to replace; **CONVERT is 17.4%**, which TIES imports alone, so `insert_top_level` serves the **largest** population and *"cheapest first = largest first"* is FALSE. **Criterion 3 is D1's ACCEPTANCE CONDITION, not a gate** — the freeze is provisional until it runs, and **P3-D10 blocks it** (recommendation already standing from s136). **`replace_unit`-only is a legitimate first increment** because harness-side detection — MANDATORY per the freeze, since the model never signals — makes it safe. Rider (a): the **locator** graduates to `LanguagePack` #5; the benchmark's applier does not (production uses `patch_file`). |
| **Superseded — the probe as s136 framed it** | `docs/plans/oficina-p3-context-assembly.md` § P3-T0 ([ref:delegate-p3-probe]) | **The apply half is CLOSED** — arm A of `ref:oficina-write-model-report` measured it at *"none — 100% by construction"*, 25 output tokens flat. The probe now measures only what arm A never covered: **dotted `Class.method`** (`locate_function` is top-level-only) and **a hardened corpus** (its filler was 20 identical `op_k` functions). **Vehicle = the EXISTING benchmark** + E-D1's prescribed hardening, not a new probe. **Criterion 1 is half deterministic** — belongs in the suite, and doubles as the negative control. Criterion 2 is re-aimed at **naming too coarse a unit** (`EvaluatedLoop` = 69% of `loop.py`), not Aider's whole-file-in-the-anchor, which (B) cannot produce. |
| **Before designing ANY part of the edit schema** | `docs/research/symbol-addressed-editing/index.md` ([ref:symbol-addressed-editing-survey]) — **§ 0, § 0a and § 0b first** | § 0: five confident claims falsified. **§ 0a (s136): two more, both about this survey's own corpus** · **§ 0b (s139): three more, and these came from MEASUREMENT — the model NEVER refuses when it needs an unaddressable statement (24/24 confident, half silently wrong), the case is 23–48% of real edits not a rarity, and the dominant class is the module CONSTANT which HAS a name (a resolver gap, not a language bound)** — and **§ 9's SCIP resolution is SUPERSEDED** (in-process AST instead; a precomputed index is stale inside a batch, and no `scip*` binary is installed here). Then § 3 (every disambiguator is positional → omit the overload slot), § 5 (anchor burden), § 7 (the refusal region). **Do NOT ship ADD/DEL/CON tagging** — udiff-l is the worst format at every size. |
| **A correct claim can be corrupted by the body that consumed it (the INVERSE, s139)** | `ref:unit-addressing-census` vs P3-D1 item 6 vs `test_writemodel_apply.py` | The census classifies `assign` as **`named`** and says the remainder is *"imports and module docstrings"*. P3-D1 item 6 rendered it as *"imports, **module constants** and the module docstring"*; a test comment copied the phrasing; **both cited the census as authority, so the error read as sourced**. It mattered because 5b measured the constant as the **largest** unaddressable class, so the mislabel had filed the biggest and most fixable slice under *unfixable by construction*. **When a document is cited a lot, check what the citations say it says.** |
| **BEFORE authoring or amending any phase plan** | `docs/vision/coding-delegate/` — `vision.md`, `decisions.md` (S1–S21, V-D1–V-D13), `evidence.md`, `integration.md` | **It has now cost FOUR sessions.** s136's pass found: **first principle 1** (*"harness code does all mechanics (**locate**, …)"*) settles P3-D1 and had never been cited; **principle 8 + token-level diff masking** is an uncited argument that lands on the flywheel; **principle 3** cuts against the entry's own token-cost framing. Re-grounding is necessary and not sufficient — **check the as-built code too** (`loop.py:263` is where T-122's remedy lives). |
| **Before touching `judge.py`, the rubric scale text, the judge persona, OR THE PROMPT LAYOUT** | `mcp-server/run-acceptance-p4.sh` (`make accept-p4`) | **Run it.** The suite fakes `chat`, so it is structurally blind to what a model is ASKED — including the layout T-129 depends on. Adding a `SEGMENTS` entry counts (s136 ran it). A1/A2 replay pinned runs; A5 drives a real run. ~35 s. |
| **Prompt assembly — what already exists** | `oficina/prompt.py` (`SEGMENTS`, P2-D2), `judge.py` (T-129), `server.py` `_build_refs_block`; `ref:mcp-keep-alive` | **THREE builders, three independently-authored ordering rules, no shared definition** (P3-D2). Measure reuse in `prompt_eval_duration_ms`, **never `prompt_eval_count`**. The win is bounded by a **15-minute** keep_alive slot. Segments as of s136: system · constraints · context · **callers** · current_file · tests · objective, then the two variable ones. |
| **T-122 — the feasibility band has TWO walls, and a named code path** | `ref:oficina-feasibility-band-measured`; P3 plan § "Relationship to T-122" and P3-D1 § vision reconciliation | 21/27 on the window axis, optimistic twice. **(b) closed on measurement.** **s136: the remedy is `_resolve_num_predict`'s `ceil(len(current_file)/4) * 2` at `loop.py:263`**, feeding `_context_overflow` — that `* 2` IS the band. Two named functions, not a subsystem. |
| **oficina — the built system** | `docs/vision/coding-delegate/.memories/KNOWLEDGE.md`; `mcp-server/.memories/KNOWLEDGE.md` | As-built invariants live in the folder memories and they OUTRANK the plan docs — **but s136 found the assembly paragraph two sessions stale** (T-135). Assembly changes must land in **two** places: `_build_stable_parts` and the `AssemblyDone` emit. Module map: the source tree in `mcp-server/README.md`. |
<!-- /arc:reading-guide -->

## watch-list

<!-- arc:watch-list -->
- **T-143** (oficina's test gate is VACUOUS when `test_cmd` cds into a subproject — every failure scores out-of-scope and is baseline-subtracted; workaround: pytest from the worktree root with `--rootdir=. -c <sub>/pyproject.toml`)
- **T-144** (the `oficina-edit` judge scores scope 5/5 on a deleted module docstring — 3/3)
- **T-145** (audit past oficina runs for vacuous passes AND false fails; re-label their `auto_verdict`s)
- **T-140** (s137's published symbol-addressed numbers — 43 tok flat, 12/12 — were measured under a THREE-kind prompt that no longer exists; s140 widened the rendered kind list to five, changing prompt bytes for every corpus, so the headline needs a `--corpus class` re-run or a restatement as measured-under-a-superseded-prompt)
- **T-139** (the write-model benchmark records no model OUTPUT, so a surprising cell cost two fresh generations to diagnose; store `content`, at least for failed cells)
- **T-135** (nothing ties `_build_stable_parts` + the `AssemblyDone` emit to their memory record; the record was 2 sessions stale before T-133 added a third omission)
- **Axis B kinds reconsideration** (still carried; s135 found it does NOT capture the response-shape question, and s136 removed `acceptance.validators` from its scope)
- **T-122** (feasibility band — (b) DEAD on measurement; two-way choice (a) vs (c), with (a)'s apply path now known-built and its code path named)
<!-- /arc:watch-list -->
