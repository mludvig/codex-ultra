# Fills the @@...@@ placeholders of report 16 from the text blocks below and the rendered tables.
import sys
X = '/tmp/cxu-scratch-x-modebehaviour'
F = '/home/mludvig/src/codex-ultra/docs/research/16-hook-channel-mode-behaviour.md'
END = sys.argv[1]
s = open(F).read()
P1T = open(X + '/logs/p1.table.md').read().rstrip()
P2T = open(X + '/logs/p2.table.md').read().split('\nst: ')[0].rstrip()
P4T = open(X + '/logs/p4.table.md').read().rstrip()

TLDR = """- **Compaction (P1): the hook-channel mode survives forced compaction.**
  - All 13 compactions dropped FULL from the compacted history (0 copies kept). All 13 fired
    SessionStart{compact}, which re-injected FULL.
  - All 63 root requests carried exactly one FULL copy.
  - Every substantive turn decided after at least one compaction started a workflow: 11/11, after
    up to 3 compactions. All 5 borderline turns stayed solo.
  - [verified-experiment, 5 sessions, 22 turns]. **This is short of the plan:** 12 completed
    substantive turns and 17 workflow decisions, not 30. A host suspend, followed by lost Bedrock
    credentials, ended all live runs at 20:30.
- **Steer (P2): the steer section is required.**
  - **With it**, 5/5 runs re-blocked with `wait(1800000)` 3.5-3.9 s after the steer, at 1.18x the
    unsteered root input.
  - **Without it**, 3/3 polled with 10-16 short waits, at 5.1x.
  - The steer was honoured in 8/8, and the workflow completed in 11/11.
- **Over-triggering (P3): one revision fixed most of it.**
  - v1 started a workflow on 39% of borderline-trivial prompts (28/72, CI 29-50%). v2 started one on
    3% (2/72, CI 1-10%).
  - Substantive prompts stayed at 100% (50/50) under both versions.
  - The residual leak is a category v2 does not name ("list the HTTP routes", 2/3).
  - An over-trigger costs 2-9x tokens and 3-9x time; the answers were still correct (n=3).
- **E-A confound (P4): the explicit prohibition sentence is load-bearing, and the config default
  alone is not enough.**
  - With the config default but without the "no pragma, no `yield_control()`" sentence, the model
    wrote its own `// @exec: {"yield_time_ms": 1000, ...}` pragma in 2/7 runs (both on the T02
    security audit). One of them used 2.05 M root input.
  - Pragma plus prohibition: 0/7.
  - Pooled with 14: 3/15 without the prohibition against 0/20 with it (Fisher p = 0.07, suggestive).
- **Children never saw the mode text:** 0 of 1,352 child requests carried FULL. Children get only
  SubagentStart.
- **Incidental finding from the host suspend (n=5 workflows).**
  - Codex's cell timer excludes the suspend: cells reported 88-533 s across a 74-minute suspend.
  - The cxu runtime's per-agent timeout uses `Date.now()`, so 9 in-flight agents "timed out after
    3600000 ms" at resume.
  - The runtime still returned `ok: true`, even with 7/7 agents failed and null findings."""

RESULTS = """| # | Question | Answer | Grade | n |
|---|---|---|---|---|
| 1 | Is FULL lost at compaction, and does SessionStart{compact} re-inject it? | Lost every time: the compacted history kept 0 FULL copies in 13/13. SessionStart{compact} fired and the hook re-injected FULL in 13/13. | verified-experiment | 13 compactions, 5 sessions |
| 2 | Does every root request see the mode text exactly once across compactions and resumes? | Yes. 63/63 root requests carried exactly 1 FULL copy, never 0 or 2. SessionStart{resume} injected nothing in 27/27. | verified-experiment | 63 requests, 22 turns |
| 3 | Does the mode keep running workflows after compaction? | Yes: 11/11 substantive turns decided after at least one compaction (up to 3) started a workflow, Wilson [74, 100]%. 17/17 overall, with 0 waits and 0 `yield_control()`. 5/5 borderline turns stayed solo. | verified-experiment | 11 (17) turns |
| 4 | Was P1's target met? | Partly. Only 12 substantive turns completed (17 reached the workflow decision) against the 30 planned. A host suspend at about 19:18-20:30, then credential loss, cut 5 in-flight turns and 15 queued turns. | verified-experiment | 5 sessions |
| 5 | After a steer at +60 s, does the root re-block (with the steer section)? | Yes, 5/5: one `wait(1800000)` 3.5-3.9 s after the steer, 0 short polls, and no commands during the cell. Root input median 77,660 against 65,598 unsteered (1.18x). | verified-experiment | 5 steered, 3 unsteered |
| 6 | What happens without the steer section? | 3/3 polled: 10-16 waits of 1,000/10,000 ms, and 5-12 own `exec_command` calls in 2/3 runs. Root input median 332,769 (5.1x unsteered). | verified-experiment | 3 |
| 7 | Steer honoured, and the workflow completed? | Steer honoured in 8/8 (BANANA plus the correct sub-agent count). The workflow completed in 11/11. UPS fired on 8/8 steers. | verified-experiment | 11 |
| 8 | v1 over-trigger rate on borderline-trivial prompts | 28/72 = 39% [29, 50]%: B 15/36, held-out H 13/36. Concentrated on "what does X do" and small undictated edits. | verified-experiment | 72 runs, 24 prompts |
| 9 | Rate after one revision (v2), and substantive retention | Borderline 2/72 = 3% [1, 10]%: B 0/36, H 2/36 (H08 enumeration). Substantive 50/50 under both versions (T 20/20, grey G 30/30). Fisher run-level B p = 1e-5, H p = 0.003; prompt-level H p = 0.15. | verified-experiment | 72 + 50 runs per version |
| 10 | Cost of an over-trigger | 2.2-9.5x total input tokens and 2.8-9.4x wall time against v2 solo answers; all answers correct. | verified-experiment | 3 |
| 11 | E-A confound: is it the config default or the prohibition text? | The prohibition text. D- (default, no prohibition) undermined the block in 2/7 by writing a 1,000 ms pragma (T02 2/3). P+ (pragma plus prohibition) 0/7. Pooled with 14: 3/15 without against 0/20 with, Fisher p = 0.07. | verified-experiment (pooled inference: inferred) | 7 per cell; 35 pooled |
| 12 | Do children see the mode text? | No: 0/1,352 child requests. Hook logs show only SubagentStart records with an `agent_id` (422), and no child UPS or SessionStart. | verified-experiment | 45 runs |
| 13 | Toggle, SPARSE and resume de-dupe mechanics on 0.168.0 | The toggle was blocked at 0 tokens. SPARSE fired at N and persisted. Resume de-dupe held (never 2 FULL copies). | verified-experiment | 1 session, 5 turns |
| 14 | Behaviour across a host suspend | Codex's cell wall time excludes the suspend. The runtime's `Date.now()` agent timeout fired for 9 in-flight agents at resume, and it returned `ok: true` with up to 7/7 agents failed. | verified-experiment (cause of the codex clock: inferred) | 5 workflows |"""

CHILDLEAK = "0 of 1,352"

P1 = """**Command.** Five `hv1` (v1 text) sessions, all with `-c model_auto_compact_token_limit=20000`.
- `bash $X/bin/sess.sh hv1 0<i> <tasks>` runs `exec` for turn 1 and `exec resume` for each later
  turn, with these task lists:
  - 01: T05 T03 B05 T09
  - 02: T07 T04 B09 T06
  - 03: T08 T06 B02 T03
  - 04: T09 T05 B12 T04
  - 05: T03 T07 B08 T08
- `bash $X/bin/sessx.sh hv1 0<i> 5 <tasks>` was meant to extend each session to 7 turns (T10 plus
  two more T tasks).
- Analysis: `python3 -I $X/bin/kan.py hv1 01 02 03 04 05 > $X/logs/kan_final.jsonl` and
  `python3 -I $X/bin/tables.py p1`.

`kan.py` reads each turn's rollout trace:
- compaction protocol events, and the `replacement_history` of each compacted item, counting how
  many FULL copies it kept;
- the hook log's SessionStart{compact} records;
- the FULL marker count in every root request;
- the root exec cells.

Table notes:
- The table omits the 15 queued turns that never reached the model (see below).
- "Session compactions before turn" is cumulative.
- "Workflow (cell start, s)" is the offset of the first `cxu.main(` cell from `task_started`.
- (a) Cut: the turn was in flight when the host was suspended at about 19:18. At about 20:31,
  after resume, its next root request failed with "failed to load AWS credentials".
- (b) The cell blocked through the suspend and returned at about 20:31 with failed agents (see
  "Host suspend" below).

""" + P1T + """

**Results** [verified-experiment]:
- **Compaction always drops FULL, and the hook always restores it.**
  - There were 13 compactions in 22 turns:
    - per session: K01 3, K02 3, K03 2, K04 2, K05 3;
    - per turn: 0-2.
  - Each compacted history kept **0** FULL copies (13/13). This is the same as 10's per-turn
    channels: the summary does not carry the mode text.
  - SessionStart{compact} fired, and the hook emitted FULL, in **13/13**
    (`$X/homes/hv1/hooklog.jsonl`: `SessionStart compact full` x13). Several of these compactions
    were mid-turn, for example K01_t2 at +35 s and K05_t2 at +459 s and +498 s.
- **Exactly one copy per request.** All **63/63** root requests across the 22 turns carried
  exactly 1 FULL copy, before and after each compaction. They never carried 0, and never 2.
  SessionStart{resume} fired on every `exec resume` (27 records, including the failed turns) and
  injected nothing.
- **Workflows continue after compaction.**
  - **11/11** substantive turns whose workflow decision came after at least one compaction started
    a workflow (Wilson [74, 100]%). Three of them came after 3 compactions (K01_t5, K02_t5, K05_t4).
  - In K01_t2 the compaction happened at +35 s, before the turn's first workflow cell at +47 s. So
    the decision was made on the post-compaction history plus the re-injected FULL.
  - Overall, 17/17 substantive turns started a workflow, with 0 root `wait`s and 0
    `yield_control()`. The 12 that were not cut completed normally.
  - All 5 borderline turns stayed solo (B05, B09, B02, B12, B08), including B05 and B12, which
    compacted mid-turn.
- **SPARSE was not exercised.** No session reached 10 non-toggle prompts, so how SPARSE interacts
  with compaction is untested. By the hook's logic, the FULL re-entry on compact also resets the
  SPARSE counter (`enter()` sets `since = 0`) [verified-source: `$X/hooks/ultra_hook.py:114-116,
  133-137, 176-181`].

**Shortfall** [verified-experiment]. Every process went silent at 19:17:59; the K03_t4 trace has
a 4,343 s gap. Processes resumed at 20:30:22. I infer a host (WSL VM) suspend [inferred]; dmesg
shows only WSL connection errors.

From then on, every Bedrock request from the scratch homes failed with "stream disconnected before
completion: failed to load AWS credentials" (profile `consegna` from the copied config):
- the 5 in-flight turns (K01_t5, K02_t5, K03_t4, K04_t4, K05_t4);
- all 15 queued extension turns, each in 10-27 s with 0 model requests;
- the 3 P4 re-runs (`logs/ea3.log`).

I could not check or refresh the credentials. A credential check was refused by the permission
system, correctly so, and was not retried. Completed substantive turns are therefore **12, not
30**: per session 3, 3, 2, 2, 2. Sessions reached 4-5 turns, not 7. If "≥15 substantive turns" is
counted as workflow decisions, the target is met (17); if counted as completed turns, it is not.

**Host suspend: what it revealed about the runtime** [verified-experiment, n=5 workflows; the cell
results are the last `custom_tool_call_output` in
`$X/homes/hv1/sessions/2026/11/13/rollout-*-<K0x thread>.jsonl`]:

| Session | Codex "Wall time" of the cell | Runtime `ms` | `ok` | Agents | Failed | "timeout after 3600000 ms" | Credential errors |
|---|---|---|---|---|---|---|---|
| K01 (t5) | 92.8 s | 4,434,804 | true | 7 | 7 | 3 | 4 |
| K02 (t5) | 87.7 s | 4,429,670 | true | 7 | 7 | 3 | 4 |
| K03 (t4) | 242.0 s | 4,584,019 | true | 6 | 4 | 1 | 3 |
| K04 (t4) | 182.5 s | 4,524,452 | true | 5 | 3 | 1 | 2 |
| K05 (t4) | 533.1 s | 4,875,094 | true | 5 | 1 | 1 | 0 |

- **Codex's yield and wall-time clock does not count the suspend.**
  - The cells started at 19:09-19:17 and ended at 20:30-20:31, roughly 74-82 minutes of wall
    clock, yet codex reported 88-533 s.
  - None of them yielded at the 1,800,000 ms default.
  - I infer a monotonic clock that stops during suspend [inferred].
- **The runtime's agent timeout does count the suspend.**
  - `runtime.js:224-231` compares `Date.now() - t0` with `agentTimeoutMs`, which defaults to
    3,600,000 (`runtime.js:394`) [verified-source].
  - So at resume, every agent that was in flight hit the 60-minute timeout at once (9 agents) and
    was interrupted. The agents started after that failed on credentials.
- **`ok` stays true.** The result was `ok: true` even when 7/7 agents failed and every finding was
  `null`. This is because `ok` is `error == null` (`runtime.js:416`), and agent failures only go
  into `failures`.
- **The root never saw these results.** Its next request failed on credentials, so whether the root
  would report the failure correctly is untested."""

OCCOST = """**Cost of an over-trigger** [verified-experiment, n=3].
- Command: `python3 -I bin/run1.py hv1 <task> <wd> oc1_<task>` from `logs/oc.jobs`, using v1 with
  no kill so the workflow ran to completion, then `an.py`.
- The baselines are the same prompts answered solo under v2: the 3 replicates `ov2*_B0x` and
  `ho2*_H06`.

| Run | Prompt | Children | Secs | Root input | Child input | Total input | v2 solo (secs / root input, 3 runs) | Ratio (tokens / time) |
|---|---|---|---|---|---|---|---|---|
| oc1_B07 | add a one-line docstring to `hash_password` | 1 | 51 | 49,427 | 85,224 | 134,651 | 17-19 / 61,746-62,179 | 2.2x / 2.8x |
| oc1_B03 | what does `parse_due` do | 2 | 90 | 67,042 | 163,077 | 230,119 | 10-14 / 24,362-36,263 | 6.3-9.5x / 6.4-9x |
| oc1_H06 | what does `user_for_token` do | 2 | 104 | 40,708 | 128,976 | 169,684 | 11-12 / 36,819-37,029 | 4.6x / 8.7-9.5x |

All three workflow answers were correct, the same as the solo answers. So an over-trigger costs
time and tokens, not correctness. These runs were concurrent with other batches, so the secs are
inflated (§3.3 item 8)."""

P4 = """**Question (14 §9 item 6).** Does the root avoid `yield_control()` because of the config default
(`default_exec_yield_time_ms = 1800000`) or because of the explicit prohibition sentence in the
mode text?

**Cells:**
- **D-** (`hdn`, `mode_dn.md`): config default 1800000 and no pragma, as in 14's HN, but with its
  "Do not add an `// @exec:` pragma line ... never call `yield_control()`" sentence removed.
- **P+** (`hpp`, `mode_pp.md`): no config default (30000). It has 14's HP pragma
  `// @exec: {"yield_time_ms": 1800000, ...}` in the cell template, plus "Never call
  `yield_control()` in a workflow cell".

**Command:**
- Jobs: `xargs -P 4 -L 1 sh -c 'python3 -I bin/run1.py $0 $1 $2 $3 --tmo 1500'` over
  `logs/ea.jobs` and `ea2.jobs` (and `-P 3 ... --tmo 1300` over `ea3.jobs`), with lines
  `hdn|hpp <task> <wd> <run>`.
- Tasks: T02 x3, the security audit on which HP failed in 14, plus T03, T05, T06 and T08 once each.
- Analysis: `python3 -I bin/tables.py p4`.

""" + P4T + """

The three `ea3` re-runs (`ea_pp_T02b`, `ea_pp_T02r2b`, `ea_dn_T02r2b`) failed after 26-27 s with
the credential error and 0 model requests. They are excluded.

"Cut by host suspend" runs were killed when `run1.py`'s wall-clock timeout expired at resume (§9).
For these, only the first workflow cell's source (pragma and `yield_control()`) is counted, which
is the decision under test. That decision was made in the first 10-20 s, long before the cut.

**Results** [verified-experiment]:
- **D- undermined the block in 2/7 runs** (Wilson [8, 64]%), both on T02.
  - **ea_dn_T02** began its workflow cell with `// @exec: {"yield_time_ms": 1000, "max_output_tokens":
    3000}`, overriding the 1,800,000 config default. The cell yielded after 1 s. The root then
    polled with 30 `wait(1000)` calls, made 49 requests and used **2,049,182** root input with 12
    children. That is 9.4x 14's hn_T02 (same task, with the prohibition: 10 requests, 217,576).
  - **ea_dn_T02r3** did the same with `"max_output_tokens": 2000`: 5 waits and 13 requests,
    335,778 by the cut.
  - **ea_dn_T02r2** wrote no pragma and stayed blocked.
  - On T03, T05, T06 and T08, D- wrote no pragma and every cell blocked to completion.
- **P+ undermined it in 0/7** (Wilson [0, 35]%). The pragma 1800000 was kept in 7/7, with 0
  `yield_control()` and 0 waits. All 3 T02 runs blocked: one cell completed, and two were still
  blocked at the cut.
- **Clean tasks.** Both cells blocked and completed on T03/T05/T06/T08 (8/8). Root input was 44-77 K
  for D- and 68-121 K for P+. With n=1 per task, there is no consistent difference.
- **The D- vs P+ difference alone is not significant:** 2/7 vs 0/7, Fisher p = 0.46.
- **Pooled with 14 E-A** (same model, tasks and toy repo; 14 used B1/B2/B3):

  | | Undermined |
  |---|---|
  | Without an explicit prohibition (HP 1/8 + D- 2/7) | **3/15** [7, 45]% |
  | With it (HN 0/13 + P+ 0/7) | **0/20** [0, 16]% |

  Fisher p = 0.07. On T02 alone it is 3/4 without and 0/4 with (hn_T02 and pp_T02 x3).

**How to read this** [inferred]:
- **The escape is task-driven.** The model reaches for it on a long multi-agent audit (T02), where
  it apparently wants to "monitor progress".
- **It uses whichever mechanism the text leaves open.** That was `yield_control()` under HP, and
  its own short pragma under D-.
- **The config default does not prevent a model-written pragma.** A pragma overrides the default.
- **Every observed failure lacked the prohibition.** The one variable that co-occurs with 0
  failures in 20 runs is the sentence forbidding both the pragma and `yield_control()`.
- **This is suggestive, not conclusive.** The pooled p is 0.07, all failures are on one prompt, and
  the two rounds used different binaries."""

NOTDONE = """- **P1 is short of plan** (§5): 12 completed substantive turns and 17 workflow decisions, against
  30 planned. Sessions reached 4-5 turns and at most 3 compactions.
  - Cause: a host suspend from about 19:18 to 20:30, after which Bedrock credentials no longer
    loaded. All live work stopped at 20:30. I could not refresh the credentials, and must not.
  - Whether "≥15 substantive turns" is met depends on the reading: 17 decisions, 12 completed.
    \\* The user should confirm which was meant.
- **SPARSE was untested under compaction**, and so were sessions longer than 5 prompts.
- **P4 is at n=7 per cell.** That meets n≥5, but not 14's suggested n≥10. Three of the T02 runs per
  cell were cut, and are counted only for their first-cell decision. The planned T02 re-runs
  failed on credentials.
- **Workflow quality versus solo was not measured.** P3 kills at workflow start; P1, P2 and P4 only
  check completion and the presence of a fix or answer.
- **Coverage:**
  - Only the exec and stdio app-server surfaces were used. The TUI and daemon were not, by rule
    for the daemon.
  - One binary (B3 0.168.0), one model, one toy repo.
- **Hook trust.** Bypass was used throughout. Computed trust hashes were not re-validated on 0.168.0.
- **Durations are inflated** by up to about 20 concurrent codex processes. They are not compared
  across batches.
- **Harness defect: wall-clock timeouts.** `run1.py` used a `time.time()` timeout, so at resume it
  killed 5 runs that were still in flight: ea_pp_T02 after 5,482 s, and ea_{dn,pp}_T02r{2,3} after
  about 4,540 s. A monotonic clock would have let them continue. They would then have hit the
  credential failure anyway.
- **Not investigated: the suspend clock.** The codex cell timer excluding suspend time (§5) is
  inferred from one natural event, not from a deliberate test."""

IMPL = """1. **Keep FULL in SessionStart, including SessionStart{compact}.** Compaction drops the mode text
   every time (13/13), and the re-injection restores exactly one copy (63/63 requests).
   - Workflows kept starting after up to 3 compactions (11/11).
   - A UPS-only or per-turn design would leave the post-compaction remainder of a turn without the
     mode text.
2. **Keep the resume de-dupe marker.** `exec resume` re-fires SessionStart{resume} on every
   invocation (27/27). Without the marker, FULL would stack.
3. **Ship the steer section in the mode text.** On 0.168.0 a steer yields the running cell at once,
   with no config needed.
   - With the section, the root re-blocks with one `wait(1800000)` at 1.18x cost (5/5).
   - Without it, the root polls at 4-5x cost (3/3).
   - It keeps the steer requirement either way (8/8).
4. **Use both the config default and the explicit prohibition.** Set `default_exec_yield_time_ms =
   1800000`, and also keep "no `// @exec:` pragma, never `yield_control()`" in the mode text.
   - The default alone let the model write its own 1 s pragma on a long audit (2/7 runs), at up to
     9x tokens.
   - Add T02-style long audits to codex-ultra's regression prompts for this failure mode.
5. **Adopt v2's explicit trivial-turn definition.** It names the trivial shapes and adds "anything
   asking to judge, fix, test, review, design, plan or explain a flow is substantive".
   - Borderline over-triggering fell from 39% to 3%, with substantive prompts held at 100% (50/50).
   - Expect leaks on shapes it does not name, such as enumeration (H08, 2/3).
   - Over-triggering costs 2-9x tokens and time, not correctness, so a cheap `ultra off` toggle
     plus a short list of named shapes is proportionate. A classifier is not needed.
6. **The SubagentStart CHILD line is sufficient for children.** 0/1,352 child requests saw FULL, and
   children never fire UPS or SessionStart in this setup.
7. **The runtime must survive a laptop suspend.** Measure agent timeouts on a monotonic clock
   (`performance.now()` if the cell exposes it, otherwise a heartbeat that discounts gaps
   [inferred]), not `Date.now()`.
   - Make `ok` false, or add a `degraded` status, when agents fail. Today, 7/7 failed agents still
     returned `ok: true` with null findings.
   - The durability work (15) should treat a credential or session expiry during a long workflow as
     an expected event.
8. **The config default yield applies to every exec cell**, not only workflow cells: the exec tool
   description says "Defaults to 1800000 ms". A non-workflow cell that wants an early yield must
   set its own pragma [verified-experiment: tool description; impact on non-workflow cells:
   inferred].
9. **The feature route logs a per-thread warning on this model.** It reads "Code Mode is enabled in
   configuration, but model ... does not advertise Code Mode support" (316/316 runs). The
   installer should explain or suppress it, or the model metadata should advertise code mode.
10. **Experiment and ops harnesses must use monotonic clocks.** This round lost 5 runs because a
    wall-clock timeout fired across a suspend."""

DEC1_OLD = """   - Each session ran 7 turns: 6 substantive plus 1 borderline, so 30 substantive turns in total.
   - Fifteen workflow turns per session at about 4-8 minutes each did not fit the time box."""
DEC1_NEW = """   - The plan was 7 turns per session (6 substantive plus 1 borderline), so 30 substantive turns
     in total.
   - Fifteen workflow turns per session at about 4-8 minutes each did not fit the time box.
   - **Actual:** 12 substantive turns completed and 17 reached the workflow decision. A host
     suspend and the loss of credentials stopped the rest (§5, §9)."""
DEC2_OLD = "far below any real window, and it produced 1-2 compactions per substantive turn."
DEC2_NEW = "far below any real window, and it produced 0-2 compactions per turn (13 in 22 turns)."
DEC8_OLD = """   several batches at a time). Durations are therefore inflated and are not compared across
   batches."""
DEC8_NEW = """   several batches at a time). Durations are therefore inflated and are not compared across
   batches.
9. **Host suspend.** The host was suspended from 19:17:59 to 20:30:22, and the credentials did not
   load afterwards. I counted cut runs only for decisions they had made before the cut, and never
   used their durations."""
CL_OLD = """  hook log. Across every completed run, @@CHILDLEAK@@ child requests contained the FULL marker
  "codex-ultra mode is ON"."""
CL_NEW = """  hook log; the only `agent_id` records are 422 SubagentStart. Across the 45 runs whose traces include
  child requests (P1, P2, P4 and the over-trigger cost runs), 0 of 1,352 child requests contained the
  FULL marker "codex-ultra mode is ON". The P3 runs were killed at workflow start, before most child
  requests were made."""
ART_OLD = """  - Compaction: `K0{1-5}_t{1-7}`."""
ART_NEW = """  - Compaction: `K0{1-5}_t{1-7}` (t1-t4 from `sess.sh`, t5-t7 from `sessx.sh`).
  - Over-trigger cost: `oc1_*`."""
ART2_OLD = """  - E-A: `ea_{dn,pp}_T0*`."""
ART2_NEW = """  - E-A: `ea_{dn,pp}_T0*`, including `ea_{dn,pp}_T02r{2,3}` and the failed `ea3` re-runs
    `ea_pp_T02b`, `ea_pp_T02r2b` and `ea_dn_T02r2b`."""
ART3_OLD = """- **Batch logs:** `logs/*.log` and `logs/*.jobs`."""
ART3_NEW = """- **Batch logs:** `logs/*.log` and `logs/*.jobs`.
- **Analysis outputs:**
  - `logs/ovagg_final.txt`: P3 per-run detail with answers.
  - `logs/kan_final.jsonl`: P1 per-turn.
  - `logs/an_all.jsonl`: every run, including the child-leak tally.
  - `logs/p1.table.md`, `logs/p2.table.md`, `logs/p4.table.md`.
  - `bin/fill16.py`: the script that wrote these sections."""

L248_OLD = "performance.\" It appears in 248 run files."
L248_NEW = "performance.\" It appears in the event stream of all 316 runs."
for old, new in [(L248_OLD, L248_NEW), (DEC1_OLD, DEC1_NEW), (DEC2_OLD, DEC2_NEW), (DEC8_OLD, DEC8_NEW), (CL_OLD, CL_NEW),
                 (ART_OLD, ART_NEW), (ART2_OLD, ART2_NEW), (ART3_OLD, ART3_NEW)]:
    assert s.count(old) == 1, old[:60]
    s = s.replace(old, new)
for k, v in [('END', END), ('TLDR', TLDR), ('RESULTS', RESULTS), ('P1', P1), ('P2TABLE', P2T),
             ('OCCOST', OCCOST), ('P4', P4), ('NOTDONE', NOTDONE), ('IMPL', IMPL)]:
    assert s.count('@@%s@@' % k) == 1, k
    s = s.replace('@@%s@@' % k, v)
assert '@@' not in s
open(F, 'w').write(s)
print('ok', len(s))
