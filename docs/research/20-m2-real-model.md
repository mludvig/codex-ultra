# 20 - M2: real-model checks (over-trigger, steer, compaction)

Implementation round, 2026-11-14. These are the real-model exit checks for milestone M2 (`docs/PLAN.md` §8 and §9), which report 19 left owed. They ran on the plugin as shipped: FULL with its 3 edits, the hooks and the installer.

## Method

- **Driver.** `test/live/m2_real.py`:
  - `smoke`, `over`, `steer`, `compact` and `report [--out DIR]`;
  - `report` exits 0 only if every check passes.
- **Inputs and results.**
  - Prompts: `test/live/fixtures/prompts.json`.
  - Toy repo: `test/live/fixtures/tasktrack/`, report 16's repo rebuilt.
  - Results: `experiments/m2-real/results.json`.
- **Model and binary.**
  - The user's model: `global.openai.gpt-6.1-sol` on Bedrock, effort high.
  - Binary 0.168.0 (the app-server-daemon release).
- **Scratch homes.** Each batch gets one under `/tmp/cxu-scratch-m2/real/`, set up the way a user would set one up:
  - the user's `config.toml` without MCP servers and hooks, and with memories off;
  - `cxu_admin install --apply`;
  - the real `codex plugin marketplace add` and `codex plugin add`;
  - `cxu_admin trust --apply` and `doctor`;
  - the mode turned on by default.
- **No bypasses.** There is no hook-trust bypass, and the runtime is loaded from the scratch `XDG_DATA_HOME`.
- **Each run** works in a fresh git copy of the toy repo and records a rollout trace (`CODEX_ROLLOUT_TRACE_ROOT`).
- **What counts as a root request.** Only inferences on the session's own `/root` thread. Approval-reviewer sessions are excluded (finding 4).
- **The batches:**
  - **over:** 134 `codex exec` turns:
    - borderline (16's B and H sets plus 4 new enumeration prompts E01-E04) ×3;
    - substantive: T01-T10 ×2 and G01-G10 ×3.
    - As in report 16's `run1.py --killwf`, each run is killed as soon as a workflow starts: a root cell containing `cxu.main(`, or any child thread.
  - **steer:** 5 app-server runs of T03:
    - each steered at +60 s with "also include the word BANANA and the number of sub-agents the workflow ran";
    - each then run to the end.
  - **compact:** 3 sessions of `exec` plus 2 `exec resume` turns, with `model_auto_compact_token_limit=20000` (as in reports 10 and 16). The turns are substantive, then borderline, then substantive: (T01, B05, T03), (T06, H04, T09) and (T05, B12, T10).

## Results

All checks pass: `python3 -I test/live/m2_real.py report` exits 0.

| Check (PLAN §8) | Pass rule | Result |
|---|---|---|
| Over-trigger, borderline | ≤10% | **0/84**, Wilson 95% [0, 4.4]%. Every prompt 0/3, H08 and E01-E04 included |
| Over-trigger, substantive | ≥95% | **50/50**, [92.9, 100]%. Every prompt 2/2 or 3/3 |
| Steer with the shipped FULL | ≥4/5 single `wait(1800000)`; honoured 5/5 | **5/5** single `wait(1800000)`; **5/5** honoured |
| Compaction | 1 FULL per request after compaction, n≥3 | 16 compactions; **40/40** root requests with exactly 1 FULL, 31 of them after a compaction |
| Lever B | 0 grandchildren | **0** across all runs |

## Findings

1. **The shipped FULL does not raise over-trigger** [verified-experiment, `over`].
   - **Borderline:** no workflow in any of the 84 runs. All exited rc 0 with a non-empty answer, in a median of 11 s (6-48 s), using a median of 3 root requests (at most 9). The answers I spot-checked were correct, and H12's one-line edit was made.
   - **Substantive:** all 50 runs were caught on the `cxu.main` cell, in a median of 20.5 s (at most 47 s).
   - **Comparison with round 16 (mode text v2):** 0/36 on B and 2/36 on H, with H08 at 2/3. With the H08 clause added, H08 went 0/3.
   - **This is not proof the edit improved anything.** 0/84 against 16's 2/72 is within noise. What it shows is that the 3 edits did not push over-trigger up.
   - Every root request in the 134 runs carried exactly one FULL.
   - One run, G09_2, had a stream reconnect (`Reconnecting... 1/5`). It recovered, so it counts as valid and is listed in `reconnected_runs`.
2. **A steer during the cell re-blocks with one long wait and is honoured** [verified-experiment, `steer`, stdio app-server].
   - **Timing.**
     - Steers landed at 60.0-60.1 s.
     - The workflow cells started at 9.9-16.4 s and ended at 219.9-326.5 s.
     - Turns took 234-343 s.
   - **Wait.** In all 5 runs, the root's only call between the steer and the cell's end was a single `wait(1800000)`. It came 3.5-4.2 s after the steer, against 3.5-3.9 s in round 16.
   - **Honoured.** All 5 final answers contain BANANA and the exact number of children in the trace (4, 6, 5, 7 and 5).
   - **Cost.** Root input was 90-110k tokens per run.
3. **FULL survives compaction by re-injection, not by being kept** [verified-experiment, `compact`].
   - **Re-injection.** The 3 sessions compacted 6, 7 and 3 times. All 16 compactions came inside a turn, and none while a workflow cell was running:
     - 13 came after the cell had returned, during the root's synthesis requests;
     - 2 came at the start of a third turn, before its cell;
     - 1 came in a borderline turn.
   - **Copies.**
     - Every compaction's `replacement_history` held 0 copies of FULL.
     - In every case the rollout's next items are a `turn_context` and a FULL developer message: 16/16 re-injected.
   - **Resume.** None of the 6 `exec resume` turns added a second copy, so the SessionStart {resume} dedupe held.
   - **Workflows after compaction.** The third turn of each session started its workflow after 5, 2 and 2 compactions, and completed with 4, 4 and 7 children.
   - **Grandchildren.** The 9 turns ran 55 children with 0 grandchildren.
   - **Comparison with round 16:** 13/13 re-injected and 63/63 requests correct.
4. **The approval reviewer looks like a root in the trace, and gets no FULL** [verified-experiment, all batches].
   - **What the reviewer is.** Each reviewer is its own session with `agent_path: /root`. Its session metadata says `session_source: {"subagent": {"other": "guardian"}}`; the real root says `"exec"`.
   - **How many.** In every steer and compaction turn there was one reviewer session per thread: the root and each child. There were 388 in total.
   - **The one inference.** Only one reviewer made an inference: in K2_t3 it allowed an `rm -rf` of `__pycache__`. That request had no FULL, which is correct; the hook skips guardian sessions (PLAN §3.2).
   - **Effect on this report.** The first report pass counted that inference as a root request and failed the compaction check (40/41). `m2_real.py` now reads `session_source`; re-reading the 134 over-trigger runs with the fix changed none of their numbers.
   - **Who else needs this.** Any trace-based tool needs the same filter, including the M3 eval.
5. **The answers state the evidence status** [verified-experiment, `steer` and `compact`].
   - All 11 completed workflow answers say the evidence is ungated (`cxu/0.1.0` has no verification gate until M4). Ten use the word UNGATED; K2_t1 writes "ungated".
   - They also give the agent counts and a link to `report.md`.

## Choices made in this round (not dictated by the plan)

- **Binary.** The real-model runs used 0.168.0 only; the mock checks in report 19 cover all three binaries.
- **Fixtures.** Report 16's toy repo and prompt sets now live in `test/live/fixtures/`, so the checks can be re-run.
- **E01-E04.** PLAN §8 asks for "enumeration prompts"; the four used here were written for this round.
- **Mode on.** The mode was turned on by writing `PLUGIN_DATA/default`, the file `ultra default on` writes (report 19, `mode.default`).
- **Trust.** The workdirs were trusted in the scratch config, so no trust prompt appeared.
- **Kill on detect.** Substantive over-trigger runs were stopped as soon as a workflow started. They show that a workflow was chosen, not how good it was.
- **What counts as passing.**
  - A recovered stream reconnect counts as a valid run.
  - "Honoured" means BANANA plus the exact child count from the trace.
  - Compaction's n≥3 is read as at least 3 compactions; there were 16, across 3 sessions.
- **Steer path.** The steer was sent with the app-server's `turn/steer`, not typed into the TUI.
- **A new report.** This is report 20 rather than an addendum to report 19.

## Not covered here (owed elsewhere)

- **The Stop guard and `ultra resume`/`ultra cancel` with a real model.**
  - No real run hit the guard. Over-trigger runs were killed, and every workflow cell in the steer and compaction runs finished before its turn ended. That left 0 Stop blocks and 0 `hook_prompt` items in any rollout.
  - Whether the real model obeys them stays [inferred]; this belongs to M6.
- **Lever B with a real model.** There were 0 grandchildren, but also 0 PreToolUse denials: no child tried to spawn. The deny path itself is covered only by the mock (report 19, `leverB`).
- **Compaction while a cell runs.** None of the 16 happened during a cell. While the root is blocked in a single `wait`, it makes no model request, so auto-compaction probably has no point at which to fire [inferred].
- **The TUI.** Steers went through the stdio app-server (M6, M7).
- **Answer quality.** Workflow answers have not been compared with solo answers (M3, M5).
- **Breadth.** Only one model, one toy repo and one binary were tested.
