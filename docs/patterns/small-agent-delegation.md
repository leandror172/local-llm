# Delegating work to subagents: cut it small

*For the session that writes the briefs. Do not put this file on a subagent's reading list.*

<!-- ref:patterns-small-agent-delegation -->
## Small-agent delegation — the shape that ran to its end

**The rule.** Work handed to a subagent is cut so that ONE agent needs about fifty tool calls: one family of
decisions, one new file, one fragment. ONE agent at a time. Each agent leaves a fragment; the main session puts the
fragments together and re-runs every count before the next agent starts.

**What it is measured on** (this repository, 2026-12-24, the session-tracking package's tests). Over two weeks sixteen
runs of this build were stopped by safeguards — fifteen agents and once the main session — most of them builders, five
on this one piece of work; the last two that day, one before its first step and one 74 tool calls in. The same work,
cut small, then ran to its end **fourteen times in a row**: four builders of mutation rows (55, 53, 56 and 55 tool
calls), six builders of one test file each (57, 70, 41, 50, 64, 72), two read-only checkers (25, 33) and two mends by
the agents that had written the files, resumed by message (21, 15). About 105,000 to 160,000 tokens each. 67 mutation
rows and six test files landed from them.

**Measured again on 2026-12-28, on another kind of work** — a code review's candidates, each reproduced by a run:
seven more runs to their end, none stopped, so twenty-one in a row. Three verifiers that build scratch worlds and leave
a reproduction tool (58, 49 and 46 tool calls), three read-only checkers that run the tool again and try to refute each
verdict (55, 49, 47), one read-only lookup (43). Between 219,000 and 272,000 tokens for a verifier and its checker
together, 95,000 for the lookup. These ran through the Workflow
tool, one script per cut: the verifier, then its checker only if the verifier ended with verdicts; an empty return
ends the script and nothing is relaunched. The first verifier took 58 calls on the simplest worlds, so the cut after it
was halved before its launch.

**The shape.** All of it changed at once, so which part matters is NOT isolated — keep the whole shape.

1. **Small.** About fifty tool calls (41 to 72 measured), a report under 70 to 90 lines, a final message under ten.
2. **One kind of work per agent:** rows only; or one new test file with its rows; or a read-only check of one half.
3. **A brief that is whole in itself** (100 to 130 lines): it points at no other brief and no shared rules file.
4. **A closed list of what may be read**, with LINE RANGES for large files — 68 lines of a 257-line specification in
   place of all of it; the helpers of a sibling file by their lines, one finished story as the model.
5. **Six rules:** one tool call per response · no advisor, no subagent, no local model · nothing runs against a real
   repository, `HOME` inside the agent's scratch · delete nothing · every call in the foreground, with an explicit
   timeout, redirected to a file, no call past about two minutes · on a refusal or a "no verdict": stop, write what
   you have, end.
6. **A ready-made tree to copy** (the main session unpacks the commit once) and **a fragment as the deliverable**
   (two small block files; one new file), never an edit of a shared file in place.
7. **One at a time.** The main session re-runs each agent's counts — CPU only, no tokens — before it launches the
   next. Any stop ends the series: relay the notice, check the tree read-only, wait for the user.
8. **Calibrate on the first agent:** past about sixty tool calls, halve the cuts that remain.
9. **A mend goes back to the agent that wrote the file**, resumed by message, the rules restated in the message.

**What did not decide it, each tried alone that day:** the brief's wording (a brief holding none of the words the
error text lists was stopped; briefs holding them have run to their end), and taking the local model out (the next
builder got past its start and was cut off later). Nor is it rule 1 of the six kept to the letter: each of the seven
agents of 2026-12-28 sent more than one tool call in a response two to four times, said so in its report, and ran on.

**What stays true whatever the cut.** A subagent's count is a claim until the main session re-runs it. Whoever
writes does not clear: a read-only checker reads each test's name against its assertion, with drifts of its own — two
such checkers found one weak test in seventeen with 58 drifts. Predictions are written before the runs. A count shown
beside an answer exposes a broken instrument ("measured drifts: 0" was the instrument, not the rows).

**A brief's skeleton** — the headings to copy:

- **Title:** what you write, what you never touch; "this brief is whole in itself".
- **Names:** the repository (LIVE), the working folder, the read-only tree, your scratch (`mktemp -d -p …`), the ONE
  file you write outside it.
- **What you may read — a closed list;** everything else out of bounds, the trees to keep away from named by PATH.
- **Rules** — the six above.
- **The cuts:** a table; your dispatch message names your row — its ids, its new file, its labels, exactly what to read.
- **The work:** Step 0, the controls (the unchanged copy is green, a known drift is red); then numbered steps; each
  predicted answer written into the report BEFORE its run.
- **The proof,** in order. **The report:** each section the moment its work is done; a count names its command; then
  Not measured · Memory suggestions · Scratch folder · Disclosures. **The final message:** at most eight lines.

Six briefs of this shape are kept on the machine that ran them (git-ignored), under
`.claude/local/session-arcs-phase3/briefs/`: `T-262-rows.md`, `T-262-tests.md` and `T-262-check.md` (rows, a test file,
a check of tests); `T-263-verify.md`, `T-263-check.md` and `T-263-known.md` (a verifier that runs and records, a
checker that tries to refute, a lookup that quotes).
<!-- /ref:patterns-small-agent-delegation -->
