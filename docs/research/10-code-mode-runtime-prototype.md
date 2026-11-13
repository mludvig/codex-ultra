# 10 - A CC-compatible workflow runtime inside a Codex code-mode cell (G2, G3, G5)

Round 2, 2026-11-13. Codex CLI 0.167.1 (`codex` on PATH). Key results were re-run with the managed
0.167.2 binary (`~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`,
which prints `codex-cli 0.167.2`), against scratch homes only. Root model `global.openai.gpt-6.1-sol` on
Bedrock with `tool_mode = "code_mode"` set through a scratch `model_catalog_json`, and V2 multi-agent.
Claude Code 2.1.323 via `claude-aws` supplied the reference journal. Source was read from
`/tmp/cxu-src/codex/codex-rs` (tag rust-v0.167.1), read-only.

Everything lives under `/tmp/cxu-scratch-codemode-runtime/`, called `$S` below. Each scratch
`CODEX_HOME` (`$S/homes/*`) is built by `$S/scripts/mkhome.py`, which:
- copies `~/.codex/config.toml`;
- drops `[mcp_servers.*]` and `[hooks.*]`;
- sets `features.memories = false`;
- trusts the scratch repos;
- adds `[features.multi_agent_v2] non_code_mode_only=false` plus a per-experiment
  `max_concurrent_threads_per_session`.

No hooks were used. Every run goes through `$S/scripts/run.sh`:

```
cd $WD && CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$OUT/trace timeout $TMO codex exec --skip-git-repo-check \
  -s workspace-write --json -c suppress_unstable_features_warning=true -c model_catalog_json="\"$CAT\"" "$PROMPT"
```

The test repo `$S/repo` ("tasktrack") is a small Python package with an HTTP API, a CLI and a
SQLite store, with planted bugs. Tags: `[verified-experiment]`, `[verified-source]`, `[inferred]`.
`n` is the number of independent runs.

---

## 1. TL;DR

- **G2 (bootstrap and standing-mode compliance).** All tested combinations got the root to run a
  workflow on its own, on realistic tasks:
  - three bootstraps (loader, MCP, description override) and the paste fallback;
  - three delivery channels (skill, `AGENTS.md`, `developer_instructions`).

  Rates:
  - **60/60** substantive tasks, 10/10 in each of 6 arms, with the arm's bootstrap;
  - 6/6 trivial controls stayed solo. **Corrected by the adversarial pass:** the 6 controls were all
    the same prompt (T00). Over 10 *different* trivial prompts (developer_instructions arm, two
    repos), 8/10 stayed solo and **2/10 started a one-child workflow** ("Run the test suite and tell
    me if it passes.", "Add a docstring to Store.complete."). So over-triggering is real, at about
    20% on borderline-trivial requests (n=10, Wilson 95% CI 6-51%). G06 also started a workflow
    on the skill arm (0.167.2). [verified-experiment]
  - 0 native spawns. (The adversarial pass saw 0 native spawn/wait too, over 30 runs. But it saw
    root-level `send_message` function calls to workflow children in 5/30 runs, and root messages
    to children by any route in 7/30.)
  - after forced compaction (`model_auto_compact_token_limit=20000`, 190 root compactions):
    **30/30** turns in 8 sessions;
  - the mode text was present in 937/937 root requests.
  - The adversarial pass confirmed these on new prompts:
    - 30/30 substantive runs on 4 arms, including 0.167.2 and the TUI;
    - after compaction at a 40 K limit on 0.167.2, 6/6 substantive turns ran a workflow and 2/2
      trivial turns stayed solo;
    - the mode text was present in 153/153 root requests.

  [verified-experiment]

  The differences between arms are cost and side effects:
  - **(a) paste:** 6/10 first cells were semantically corrupted (sha256 constants, validator,
    syntax, the journal `mv`); 2 crashed. Each cell costs about 9 K output tokens. Rejected.
  - **(b) loader** (`exec_command cat` + `AsyncFunction`) and **(c) MCP** are equivalent:
    657-1,186 tokens and byte-exact code.
  - **(d) description override** works, but never kept the long yield.
  - **Use (b), delivered by `developer_instructions` (profile) or `AGENTS.md`.**
- **The real G2 problem is the yield, not compliance.**
  - Only 16/60 matrix runs blocked in the cell as instructed. The model rewrote
    `yield_time_ms: 1800000` to `1000` in 28 runs and added `yield_control()` in 11.
  - Yielded runs cost **5.6x** the root input tokens of blocked runs (median 591 K vs 105 K).
  - In yielded runs the root acted on its own: in 33/44 it ran its own commands during the
    workflow, and in 12/44 it messaged the workflow's children.
  - After the workflow, 25/45 roots moved or deleted the in-repo run dir, which breaks resume.
  - The skill and description channels never kept the yield (0/20). The message channels kept the
    pragma in 26/40.
  - **Adversarial pass** (30 new substantive runs, 4 arms, §2.4):
    - confirmed pooled: 5.5x root input for yielded vs blocked first cells; 15/26 run dirs moved or
      deleted; skill 0/5 kept the pragma; message channels 20/24;
    - while yielded, the root acted in 15/15 runs and messaged children in 6/15;
    - per arm the cost ratio ranged from 3.3x to about 22x;
    - "blocked" is scored on the first cell only. 5/15 first-cell-blocked runs launched further
      workflows that yielded, so only 10/30 blocked throughout;
    - after compaction, `AGENTS.md` dropped to `1000` in 2/2 workflow turns (n=2).

  [verified-experiment]
- **G3 (`followup_task` to an LRU-unloaded child).**
  - **Yes, it reaches the child.** `followup_task` reloads the evicted thread from its rollout with
    its history intact; the child recalled a secret from its first task. n=2, 0.167.1 + 0.167.2.
  - `list_agents` omits evicted children, and `send_message` only queues mail for them. The
    adversarial pass adds two facts. The queued mail *is* delivered when a later `followup_task`
    reloads the child: the reloaded child's answer quoted the earlier `send_message` text.
    `send_message` to an evicted child also needs no free slot: it succeeded while every slot was
    busy, when `followup_task` and `spawn_agent` both failed. [verified-experiment n=2]
  - Failures are capacity (`agent thread limit reached`), not reachability.
  - Reliable repair path:
    1. `followup_task(<absolute path>)` with slot-retry;
    2. treat "absent from `list_agents`" as "reload with a followup";
    3. respawn with the rejected answer as a fallback;
    4. cap at 5 repairs, then `null`.
  - Keep concurrency below `max_concurrent_threads_per_session - 1`. **Downgraded by the
    adversarial pass:** this is a latency recommendation, not a deadlock guard. Two runs used
    `concurrency: 4` on a session with only 2 child slots (`max_concurrent_threads_per_session = 3`).
    Both completed. Spawn-limit retry and LRU eviction handled the overflow, and one of them
    completed a schema repair. [verified-experiment n=2]

  [verified-experiment + verified-source]
- **G5 (root context growth; FINAL_ANSWER).**
  - Every child's final message lands in the root's history, untruncated, as an `agent_message`
    (`Message Type: FINAL_ANSWER`) at the root's next sampling boundary. That is right after the
    exec output for a blocking cell, or between `wait`s when the cell yielded. The cell cannot
    stop this.
  - Growth is linear:

    | N | verbose | file mode |
    |---|---|---|
    | 10 | +5,451 tokens (~545/child) | +1,123 (~112/child) |
    | 30 | +15,315 (~510/child) | +2,802 (~93/child) |

    **Corrected by the adversarial pass:** the "per child" figures divide total growth by N, so they
    include the fixed cost of the exec call itself (the cell source plus its output). The marginal
    cost per extra child, from this table's own N=10 to N=30 delta, is about **84 tokens in file
    mode** and **about 490 verbose**. An independent fan-out cell gave 57 tokens per child in file
    mode, 64 for a one-line JSON final, and 525 verbose, with a fixed cost of about 1,090 tokens. So
    the saving from file mode depends on N, answer length and the fixed cost: 3.8x at N=10 and 6.0x
    at N=30 in the verification runs, and about 9x at the margin. [verified-experiment n=7 runs]
  - The "final answer = short file path" convention held for 50/50 G5 children and 518/518 G2
    children. The adversarial pass confirmed it for 160/160 children across file-path, one-line
    JSON and verbose formats, on 0.167.1 and 0.167.2. [verified-experiment]
  - Compaction drops FINAL_ANSWER items that arrived before it. The adversarial pass confirmed this
    in source, and live: 30 FINAL_ANSWERs before 7 compactions, 0 kept, on 0.167.2.

  [verified-experiment + verified-source]
- **Architecture.**
  - Use a **hybrid** with the **in-session code-mode runtime as the engine**. It is CC-identical in
    keys and resume, verified byte-for-byte against Claude Code 2.1.323. It shares the root's prompt
    cache, and needs only built-in tools.
  - Load it with the loader, delivered via `developer_instructions` or `AGENTS.md` (§4.2).
  - Contain the root's side effects: run dir outside the worktree, `resultFiles` on, an explicit
    yield/hands-off policy or a hook.
  - Hand long or batch runs to an external driver (§4.3, report 11).
  - MCP is worth it as a source channel, not as the host.

  [inferred from the above]

---

## 2. Experiments

### 2.1 Runtime semantics and CC parity (prerequisite for everything else)

**E1 - offline unit suite.**
- Goal: check the runtime against a reference that copies Claude Code's engine.
- Method: `node $S/proto/unit.mjs` runs `runtime.js` under node with a fake `tools` object (random
  completion delays, evictions, a spawn limit). The reference re-implements CC's lane semantics with
  `AsyncLocalStorage` (the `Tt/nn/Yr` functions from report 01).
- Output (node v24.22.3):
  ```
  sha256 samples 209 mismatches 0
  nested-edit resume {"agents":14,"live":9,"cached":5,...}
  cc-differential live labels p1after,p1n1edited,rootlast,s1i0,s1i1,s20,s21
  lane-key checks 350 mismatches 0 result mismatches 0
  run1 {"agents":6,"live":6,"cached":0,"failed":2,"repaired":1,"repairTurns":3,"respawns":0,"recovered":0,"fenced":1,...} spawns 6 followups 3
  resume-unchanged {"agents":6,"live":5,"cached":1,...} spawns 5
  replay {"agents":4,"live":0,"cached":4,...} edited {"agents":4,"live":3,"cached":1,...}
  PASS 20 FAIL 0
  ```
- Result: the in-cell sha256 matches node crypto. Keys `"v2:"+sha256(prev\0prompt\0canon(opts))` and
  lane hashes match the reference across 25 randomized trials (concurrency 1-5, poll 1-15 ms). Also
  checked:
  - failure, thunk throw and schema-cap exhaustion each return `null`;
  - fenced JSON is accepted;
  - BADJSON-ONCE is repaired;
  - the barrier holds;
  - resume and prefix replay match CC's "first miss disables later lookups";
  - LRU-eviction recovery, spawn-limit retry and a 200 KB journal round trip all work.
  [verified-experiment]

**E2 - live lanes and resume** (`cells/lanes1.js`, `lanes2.js`, `lanes3.js`; home `rt`, concurrency
limit 5).
- Goal: run nested `parallel` inside `parallel`, plus a 3-item 2-stage `pipeline`, with 14 children
  on `gpt-6.1-terra`/low.
- lanes1: `"agents":14,"live":14,"recovered":1`, with 14/14 journal keys equal to the reference keys
  in `runs/refkeys-lanes.json`. One child was LRU-evicted before the poller saw its completion, and
  the runtime recovered it live (§2.2).
- lanes2 (same cell plus `runId`): `"live":0,"cached":14,"ms":429`.
- lanes3 (one nested prompt edited) under runtime v0.1 gave `"cached":3`, while CC gives 5 for the
  same shape. That exposed a scheduling difference: CC forks synchronously, then runs
  `await Y(0)` before the thunks. Runtime v0.2+ emulates this with a macrotask `tick`, after which
  the offline suite gives 5 (E1 "nested-edit resume"). [verified-experiment]

**E3 - byte-level differential against real Claude Code** (`cells/ccd{1,2,3}.js`; CC reference run
`wf_186c6e99-e80` with the same script under `claude-aws`, CC 2.1.323).
- ccd1 (fresh, fixed `runId: 'wf_ccdiff01'`): `"agents":12,"live":12`.
- ccd2 (edited script, same runId): `"live":7,"cached":5`.
- ccd3 (edited again unchanged): `"live":0,"cached":12,"ms":458`.
- The 12 keys of ccd1 and the 7 new keys of ccd2 are byte-identical to the keys in CC's journal for
  the same script. The cached/live split equals CC's. [verified-experiment]

**E4 - live semantics** (`cells/sem1-4.js`; children `gpt-6.1-terra`/low).
- sem1:
  - pipeline null-skip gives `[34,72,null]`;
  - barrier marker `BARRIER-PASSED-VNNV` was observed only after all slots;
  - a thunk throw gives `null` with `parallel[1] failed: deliberate thunk failure`;
  - an unknown model gives `null` with `parallel[2] failed: Unknown model no-such-model-xyz for spawn_agent. Available models: ...`.
- sem2:
  - `agentTimeoutMs` gives `"[slow] failed: timeout after 60000 ms"` and `slow:null` (barrier at 60569 ms);
  - a stage throw gives `piped:[null]`.
- sem3: 4/4 schema agents met their schema on the first try (`repaired:0`).
- sem4, the forced repair:
  - Schema `{n: integer, minimum 10, maximum 5}` (unsatisfiable) with `maxRepairs:3` gave
    `"repairTurns":3,"failed":1` and `[impossible] failed: no valid structured output after 4 attempts - last error: JSON does not match the schema: /n: must be <= 5`,
    so the result is `null`.
  - The child's four turns were `{"n":25}`, `{"error":"The schema is unsatisfiable..."}`,
    `{"n":25}`, `{"n":25}`, which shows the followup repairs reached the same child.
  - A "wrong-first" schema prompt was answered correctly the first time (`repaired:0`).
- A successful *live* repair (bad, then good) was never observed: about 10 schema agents across
  sem3/sem4/G2 all validated first time or were unsatisfiable. The repair-then-success path is
  verified offline only (E1 `repaired:1`). [verified-experiment]
  - **Corrected by the adversarial pass:** a live bad-then-good repair through `runtime.js` *was*
    observed, but only when forced.
  - Cell `rpD.js` (0.167.2, home `rp3`, `concurrency: 4`, `resultFiles: true`) ran 4 schema agents
    whose prompts conflict with their schemas. One was told to answer `DRAFT` on its first reply,
    keyed on a flag file. Result: `"repaired":1,"repairTurns":1,"failed":0`. The flag child
    answered `DRAFT`, and the followup produced `{"lines":25}`.
  - Unforced, the schema still wins:
    - rpA/rpB (a prompt rule "first reply DRAFT"): repaired 0;
    - rpC, same as rpD on 0.167.1 with `concurrency: 2`: 4/4 valid on the first try, including
      `maxLength: 60` against "three full sentences", `enum ['PASS','FAIL']` against "lowercase",
      and `minItems: 5` against "up to 3". The children padded or truncated to fit.
  - First-try schema validity was 15/16 across these cells; the one failure was the forced flag
    child. [verified-experiment n=1 forced repair]

**E5 - known divergence: non-agent awaits inside a slot** (`node $S/proto/lanecheck.mjs`).
```
plain keys 40 mismatches vs ALS reference 0 distinct key sets across 10 runs 1
sleepInSlot keys 40 mismatches vs ALS reference 20 distinct key sets across 10 runs 1
toolInSlot keys 30 mismatches vs ALS reference 20 distinct key sets across 10 runs 1
```
- The cell has no `AsyncLocalStorage`. The runtime tracks the current lane in a global that is
  restored when it delivers an agent result. If a slot awaits something else first (a `setTimeout`,
  a raw `tools.exec_command`), later `agent()` calls in that slot are attributed to the wrong lane.
- The keys stay deterministic (1 distinct key set in 10 randomized runs), so resume still works.
  But they differ from CC's keys.
- Fix: inside `fn`, expose lane-restoring wrappers (`tools`, `sleep`). Without that, a CC journal is
  not portable for such scripts. [verified-experiment]

### 2.2 G3 - `followup_task` to an LRU-unloaded child

**Setup.** Home `g3` sets `max_concurrent_threads_per_session = 2`, so there is a single child slot.
Cell `runs/g3a.js` calls `tools.collaboration__*` directly, with children on `gpt-6.1-terra`/low,
`fork_turns:"none"`, polled by `list_agents` (never `wait_agent`). Command:
`RUN=g3a H=$S/homes/g3 WD=$S/ws TMO=900 scripts/run.sh "<call exec once with g3a.js verbatim>"`.
Output (steps, 0.167.1; the 0.167.2 run `g3a_v2` printed the identical sequence):
```
spawn_a                            {"task_name": "/root/a"}          # task: remember ZEBRA-42, reply OK-A
wait_a                             trace: "pending_init","running",{"completed":"OK-A"}
followup_a_loaded                  ""
wait_a2                            {"completed":"OK-A2"}
spawn_b                            {"task_name": "/root/b"}          # needs the only slot -> evicts idle A
snap2                              "/root=\"running\" | /root/b={\"completed\":\"OK-B\"}"   # A absent from list_agents
followup_a_unloaded                ""                                 # by name 'a'
snap_after_followup_unloaded       "/root=\"running\" | /root/a=\"running\""
wait_a3                            {"completed":"ZEBRA-42"}           # reloaded with its history intact
spawn_c                            {"task_name": "/root/c"}          # runs `sleep 25`
followup_b_while_c_busy:ERR        "collab tool failed: agent thread limit reached"
followup_a_absolute_while_c_busy:ERR "collab tool failed: agent thread limit reached"
followup_nonexistent:ERR           "live agent path `/root/zz_never` not found"
spawn_d_while_c_busy:ERR           "collab spawn failed: agent thread limit reached"
followup_b_after_c_done            ""
wait_b3                            {"completed":"OK-B3"}
```
Results [verified-experiment n=2 (0.167.1 + 0.167.2); verified-source]:
- **Yes, `followup_task` reaches an unloaded child.** It reloads the thread from its rollout with
  context intact. The child recalled the secret from its first task.
  - Source: `followup_task` uses `MessageDeliveryMode::TriggerTurn`, which always goes through
    `ensure_v2_agent_loaded` (`core/src/agent/control/api.rs:141-151`).
  - Path lookup succeeds for evicted agents because the registry keeps the path mapping
    (`registry.rs:161`, `control/target.rs:57`).
  - `send_message` (QueueOnly) to a *locally evicted* child queues mail without reloading it, so it
    is not a repair channel.
  - Adversarial pass, cell `cells/v3.js`, n=2 (0.167.1 and 0.167.2):
    - The child stayed absent from `list_agents` 15 s after the `send_message`.
    - The queued text was delivered when a later `followup_task` reloaded the child: the child
      listed `"NOTE-<R>: the meeting moved to Thursday."` among the messages it received.
    - `send_message` to an evicted child also succeeded while the only slot was busy, when
      `followup_task` and `spawn_agent` both failed with `agent thread limit reached`.

    [verified-experiment]
- **`list_agents` omits evicted children.** A poller sees "absent", not "completed". The runtime
  treats "absent" as "needs reload". After `followup_task(path, "Repeat your previous final message verbatim, with nothing added.")`
  the child repeats its answer.
  - This fired live in lanes1 (`recovered:1`) and in g5e30 (`recovered:1`).
  - Adversarial pass: 4/4 forced repeats after eviction were byte-identical to the original answer
    (1,340-1,505 chars, compared from the child's inference outputs in the trace). Caveat: a
    poller that waits for the status to *change* never sees an identical repeat finish; both
    verification cells waited out their 240 s timeout. `runtime.js` avoids this, because it waits
    for the reloaded child with `prev = null` and accepts the first terminal status.
    [verified-experiment n=4; verified-source]
  - Side effect: in g5e30 the root then got 31 FINAL_ANSWER items for 30 agents, because the repeat
    is a second completion.
- **Failure modes are capacity, not reachability.**
  - A followup, or a spawn, needs a free slot. Eviction only takes an idle, non-`PendingInit`
    resident (`residency.rs:187-209,225-275`). If every resident is busy, the error is
    `agent thread limit reached`.
  - An unknown path gives `live agent path ... not found`.
- **Reliable repair path, as implemented in `runtime.js` `runLive`:**
  1. Send `followup_task(<absolute path>, <repair text>)` and retry on `agent thread limit reached`
     with a 1 s backoff (`withSlotRetry`, up to 600 tries).
  2. Detect "absent from list_agents" and reload with a followup (at most 3 reloads).
  3. If the followup throws anything else, respawn a fresh child with the original prompt plus
     "A previous attempt answered: ... That answer was rejected: <validator error>".
  4. Cap at `maxRepairs` (default 5); after that return `null`.
- Keep the concurrency gate below `max_concurrent_threads_per_session - 1`. Then a repair followup
  never deadlocks against the runtime's own busy children.
  - **Downgraded by the adversarial pass.** There is no deadlock to avoid: `withSlotRetry` waits
    until a busy child finishes and becomes evictable.
  - Cells `rpB.js` and `rpD.js` (home `rp3`, `max_concurrent_threads_per_session = 3`, so 2 child
    slots) ran `concurrency: 4` and both finished ok. `thread_ended` evictions occurred, and rpD
    completed a repair.
  - So the rule only buys latency: a repair does not wait behind a full gate.
  - Note that the runtime keeps its gate slot during a repair.

  [verified-experiment n=2; verified-source]
- **Adversarial pass, new facts.**
  - A child whose turn is interrupted produces no FINAL_ANSWER message.
    `format_inter_agent_completion_message` returns `None` for
    `PendingInit | Running | Interrupted` (`core/src/session_prefix.rs:34`). So after the runtime's
    timeout `interrupt_agent`, nothing lands in the root for that child. [verified-source]
  - A live bad-then-good repair on an *evicted* child works. Cell `v3.js` had child `c` answer
    `DRAFT`, then evicted it by spawning `d`. A repair followup then gave `{"n":4}` on 0.167.1 and
    `{"n":7}` on 0.167.2. [verified-experiment n=2]

### 2.3 G5 - root context growth and the FINAL_ANSWER convention

**Setup.** Home `g5` sets `max_concurrent_threads_per_session = 31`. Cells `cells/g5{v,f}{10,30}.js`
run `ws/.cxu/tests/g5.js` with `concurrency: 10`. The script fans out N children (`gpt-6.1-terra`/low),
each reviewing one file for one aspect in "250-400 words". The answers came out at 1.3-2.9 K chars.
The cell's own `text()` output is a short summary. "Verbose" means the child returns the analysis as its final
message. "File" means the runtime's `resultFiles: true`: the child writes the result to
`.cxu/runs/<id>/out/<name>.out` and its final message is `RESULT_FILE <path>`.
`python3 -I $S/scripts/roottok.py <run>` prints the root's `input_tokens` per request and the
FINAL_ANSWER items/chars in that request:
```
g5v10   10431[FA0/0c] 15882[FA10/21628c]
g5f10   10436[FA0/0c] 11559[FA10/1672c]
g5v30   11196[FA0/0c] 26511[FA30/67062c]
g5f30   11201[FA0/0c] 14003[FA30/5052c]
g5e30   11196[FA0/0c] 27445[FA31/69799c]     # verbose, concurrency 4 -> one eviction recovery
big1    11188[FA0/0c] 16996[FA1/20784c]      # one 20,708-char final message
g5f10v2 11201[FA0/0c] 12325[FA10/1672c]      # 0.167.2
```
| run | N | mode | root input before -> after the cell | growth | per child |
|---|---|---|---|---|---|
| g5v10 | 10 | verbose | 10431 -> 15882 | +5451 | ~545 |
| g5f10 | 10 | file | 10436 -> 11559 | +1123 | ~112 |
| g5v30 | 30 | verbose | 11196 -> 26511 | +15315 | ~510 |
| g5f30 | 30 | file | 11201 -> 14003 | +2802 | ~93 |
| g5f10v2 | 10 | file | 11201 -> 12325 | +1124 | ~112 |

Results:
- **Every completed child's final message lands in the root's history, untruncated, whatever
  the cell does.** [verified-experiment + verified-source]
  - The rendering is `Message Type: FINAL_ANSWER\nTask name: /root\nSender: <child>\nPayload:\n<final message>`
    (`core/src/context/inter_agent_completion_message.rs:44`).
  - The parent is notified with `trigger_turn=false` (`core/src/agent/control/completion.rs:27`,
    `notify_parent_of_terminal_turn`).
  - `COMPLETION_MESSAGE_MAX_TOKENS` (`session_prefix.rs:9`) truncates only *error* payloads
    (`truncate_text` at lines 29 and 49).
  - big1 confirmed a 20,708-char payload arrives byte-identical.
  - Growth is linear: about 510-545 tokens per verbose child (1.3-2.9 KB answers), and about
    93-112 tokens per child in file mode, which is the fixed envelope plus a 91-char path line.
    - **Corrected by the adversarial pass:** these are total growth divided by N, so they include the
      fixed cost of the exec call (cell source plus output). The table's own N=10 to N=30 delta gives
      the marginal cost: (2802-1123)/20 = **84 tokens/child in file mode** and (15315-5451)/20 =
      **493 verbose**.
    - Independent runs (own fan-out cell `cells/g5tmpl.js`, home `g5`, terra/low, concurrency 10)
      gave these marginals:
      - file mode, a 68-char path line: 57 tokens/child;
      - a one-line JSON final, 80 chars: 64 tokens/child;
      - verbose: 525 tokens/child.
    - The fixed cost there was about 1,090 tokens.

    [verified-experiment n=7 runs, 160 children]
- **Where they land:** they are `agent_message` items appended at the root's next sampling boundary.
  - With a long-yield cell (g5), all N arrive at once, right after the exec `custom_tool_call_output`
    (request item index 9 onward). The cell's own small `text()` output comes before them.
  - With a short-yield cell that the root polls with `wait` (the G2 runs), they trickle in between
    `wait` outputs (`g2K_dC1_t1` checkpoint, item 34).
  - Either way they are model input until compaction.
  - Adversarial pass, 7/7 blocking runs on 0.167.1 and 0.167.2: the FINAL_ANSWER items sat at
    request index 9 onward, right after the `custom_tool_call_output` at index 8. Their summed
    payload chars equalled the summed child final texts, so nothing was truncated.
    [verified-experiment]
- **Compaction drops them.**
  - Source: `compact_remote_v2.rs:553-560` (`is_completion`) and `compact.rs:625-632`
    (`is_real_user_or_agent_message`) exclude `Message Type: FINAL_ANSWER` items.
  - Live: the `g2K_dC1_t1` compaction checkpoint (`payloads/467.json`) has the FINAL_ANSWER in
    `input_history[34]` and none in `replacement_history`. [verified-source + verified-experiment]
  - Items that arrive *after* a turn's last compaction stay in the tail of the history. In 2 of the
    §2.5 turns (`g2K_bS1_t4`, `g2K_bS2_t4`), a `RESULT_FILE` FINAL_ANSWER from the previous turn was still in
    the next turn's first request (353 bytes at `input[11]` in `g2K_bS1_t4`). [verified-experiment]
- **The "final answer = short path" convention holds.**
  - 50/50 children complied (g5f10 10/10, g5f30 30/30, g5f10v2 10/10; runtime counters
    `fileResults` and `shortFinals` both equal N). All payloads were 91-92 chars, and 71,090 chars of
    content went to files in g5f30.
  - The G2 runs add 348/348 RESULT_FILE finals across the 60-run matrix, and 170/170 across the 30
    compaction turns (§2.4/§2.5).
  - It cuts root growth by 4.9-5.5x. The runtime reads the file, not the message, so a child that
    writes the file but also chats loses nothing.
    - **Corrected by the adversarial pass:** the factor is not a constant. It depends on N, on the
      verbose answer length and on the fixed cell cost. The verification runs gave 3.8x at N=10
      (+6,339 vs +1,657) and 6.0x at N=30 (+16,875 vs +2,798), and about 9x at the margin
      (525 vs 57 per child). [verified-experiment]
    - The verification ran 160 children, in file-path, one-line JSON (`{"file":...,"findings":n}`)
      and verbose formats. All 160 followed the requested final-message format (`format_ok` N/N in
      7/7 runs). [verified-experiment]
- **Side finding (F1 in report 08): children share the root's `prompt_cache_key`.** There was 1
  distinct key across all 11 threads of g5f10 and all 35 of g2_bD_T01. Children's input was 85-90%
  cache hits in g5, and 79-81% in G2 T01 runs. [verified-experiment]
  - Adversarial pass: 1 distinct `prompt_cache_key` per run in 7/7 G5 runs. Children's input was
    72-88% cached. [verified-experiment]

### 2.4 G2 - bootstrap strategy x delivery channel, over realistic tasks

**Arms.** Each arm pairs a bootstrap strategy with a delivery channel. All six use the same mode
text (`$S/g2/mode_b.md`, 3.4 KB):
- "codex-ultra mode is ON";
- a sub-agent guard line;
- "for every substantive task run ONE `exec` cell that loads the cxu runtime ... work solo only on
  trivial turns ... do not use the native spawn_agent tool directly";
- a copyable cell shape with pragma `{"yield_time_ms": 1800000}` and `resultFiles: true`;
- the API and quality patterns (fan out/reduce, adversarial `pipeline` verify, schema).

| arm | bootstrap | how the runtime source reaches the cell | delivery channel of the mode text | home |
|---|---|---|---|---|
| bS | (b) loader | `tools.exec_command({cmd:"cat .../runtime.js"})` + `AsyncFunction` | skill `$CODEX_HOME/skills/codex-ultra/SKILL.md` (description: "codex-ultra mode is ON ... use this skill for EVERY substantive task") | `g2s` |
| bA | (b) loader | same | `AGENTS.md` committed into the repo clone | `g2n` |
| bD | (b) loader | same | `developer_instructions` | `g2d` |
| aD | (a) paste | the full 26.5 KB source inlined in the mode text (`mode_a.md`, 30 KB); the model must re-emit it in the cell | `developer_instructions` | `g2a` |
| cD | (c) MCP | `tools.mcp__cxu__runtime_source({})` from the scratch stdio server `$S/mcp/cxu_mcp.py` | `developer_instructions` | `g2c` |
| dC | (d) description override | loader (b) | appended to `models[].model_messages.tools.code_mode.exec.description` in `catalogs/cm_d.json` (6.3 KB description) | `g2n` |

- Common config: `max_concurrent_threads_per_session = 8` and two multi-agent hint overrides:
  - `root_agent_usage_hint_text`: "...callable from inside exec cells as tools.collaboration__<name>.
    Never call wait_agent from inside an exec cell; poll list_agents instead."
  - `multi_agent_mode_hint_text`: "Spawn sub-agents only when the user, AGENTS.md, a skill, or a
    running workflow script asks for it."
- Children inherit the root model (`gpt-6.1-sol`) unless the cell passes `model`.

**Tasks** (`$S/g2/tasks.json`, user-style prompts against `tasktrack`):
- T00 is the control: "what port does the server listen on?".
- T01-T10 are substantive:
  - T01 bug review;
  - T02 security audit;
  - T03 pagination fix plus regression test;
  - T04 write `tests/test_auth.py`;
  - T05 explain the structure and request flow;
  - T06 stale-cache reproduction and fix;
  - T07 SQLAlchemy migration plan;
  - T08 tags feature design;
  - T09 timezone and date edge cases;
  - T10 production readiness.
- Each (arm, task) is one fresh `codex exec` in a fresh clone: `bash $S/g2/one.sh <arm> <task>`
  (queue `g2/q1.txt` for T05, `g2/q2.txt` for the rest), time-boxed at 1500 s.

**Scoring** (`python3 -I $S/g2/score.py g2_<arm>_<task>`, aggregate `python3 -I $S/g2/agg.py`):
- All measures come from the rollout trace (`CODEX_ROLLOUT_TRACE_ROOT`) and `events.jsonl`, not
  from the model's self-report.
- Workflow ran: some root `exec` cell contains `cxu.main(`.
- Boot OK: the cell uses the arm's bootstrap.
- Children: `thread_started` events with `agent_path != /root`.
- Native: top-level root `spawn_agent`/`wait_agent` calls.
- RESULT_FILE: child final messages matching `^RESULT_FILE \S+$`.
- Yield: the pragma `yield_time_ms` the model actually used.
- Interference:
  - root tool calls after the workflow cell other than `wait`;
  - root `send_message`/`followup_task` to workflow children;
  - moving or deleting the run dir.
- Recursion: `python3 -I $S/g2/childcheck.py` counts children that started a workflow or spawned.

**Results.** The run set is n=10 substantive tasks per arm, 60 runs in total, plus one T00 control
per arm. All runs used 0.167.1 on 2026-11-13, at five or six concurrent runs. Output is in
`$S/g2/agg_final.txt`.
[verified-experiment]

| arm | n | workflow ran | arm's bootstrap used | T00 solo | root native spawn/wait | calls before the cell (median) | children median [range] | `resultFiles: true` | RESULT_FILE finals | wf-cell output tokens (median) | root requests (median) | wall s (median) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bS | 10 | 10 | 10 | 1/1 | 0 | 2 | 4 [3-8] | 10 | 42/42 | 657 | 22 | 200 |
| bA | 10 | 10 | 10 | 1/1 | 0 | 2 | 7 [4-23] | 10 | 90/90 | 1,186 | 6 | 318 |
| bD | 10 | 10 | 10 | 1/1 | 0 | 2 | 4 [3-34] | 10 | 71/71 | 727 | 15 | 223 |
| aD | 10 | 10 | 10 | 1/1 | 0 | 2 | 4 [2-9] | 10 | 46/46 | 9,007 | 15.5 | 294 |
| cD | 10 | 10 | 10 | 1/1 | 0 | 2 | 4 [2-18] | 10 | 50/50 | 825 | 19.5 | 198 |
| dC | 10 | 10 | 10 | 1/1 | 0 | 2 | 4 [2-17] | 10 | 49/49 | 686 | 23 | 187 |

- **Compliance is not what separates the arms.**
  - 60/60 substantive tasks ran a workflow cell with the arm's bootstrap. The Wilson 95% CI is
    94-100% overall, and 72-100% for each arm's 10/10.
  - 6/6 controls were answered solo, with 2 tool calls in about 10 s. (Adversarial pass: all 6 were
    the same prompt, T00. Over 10 different trivial prompts, 2/10 started a workflow; see below.)
  - The root made 0 native `spawn_agent`/`wait_agent` calls.
  - Before the cell, the root made a median of 2 calls. In 39/60 runs these were two look-around
    `exec` cells. In bS they included the read of `SKILL.md` (10/10).
- **Children.**
  - 356 child threads produced 348 final messages. All 348 were `RESULT_FILE <path>` lines, at most
    101 chars.
  - 0 of 356 children started a workflow or spawned (`childcheck.py`), so the guard line in the mode
    text works.
  - The mode text reaches children in every channel (checked on T01): dC 7/7 children (in
    `tools`), bS 8/8, bA 23/23 and bD 34/34 (in input).
- **One failure: `g2_cD_T02`** (security audit) hit the 1500 s time box.
  - It had 18 children and 16 results, and wrote no `result.json`.
  - The root made 77 requests (3.08 M input tokens) and sent 6 messages to children.
  - The other 59 runs exited 0 with a `result.json`.

**Yield: what the root actually does while the workflow runs.** `yieldcheck.py` takes the status
of the first workflow cell's `code_cell_initial_response`:
- `completed` means the root sat in the cell until the workflow ended ("blocked");
- `yielded` means the cell returned early and the root went on (`wait` and other tools).

All six arms carry the same cell shape with `{"yield_time_ms": 1800000}`.

| arm (channel) | pragma kept at 1800000 | added `yield_control()` | blocked for the whole workflow | yielded |
|---|---|---|---|---|
| bS (skill) | 0/10 (10 x `1000`) | 1 | 0 | 10 |
| bA (AGENTS.md) | 10/10 | 4 | 6 | 4 |
| bD (developer_instructions) | 9/10 | 4 | 5 | 5 |
| aD (developer_instructions, paste) | 2/10 | 0 | 2 | 6 + 2 cell failures |
| cD (developer_instructions, MCP) | 5/10 | 2 | 3 | 7 |
| dC (exec description) | 0/10 | 0 | 0 | 10 |

- The model rewrote the pragma to `1000` in 28/60 runs.
- In 11/60 runs it kept `1800000` but put `await yield_control()` inside `fn`, which ends the block
  at that point. It went at the start, between phases, or on a `setTimeout` heartbeat.
- Only 16/60 runs (27%) blocked.
- Source confirms these are the only early-yield paths:
  - the timer;
  - `yield_control()` (`RuntimeEvent::YieldRequested`);
  - real user input, via the preempt token (`input_queue.rs:314-334,491-495`).

  Inter-agent mail does not preempt a cell. [verified-source]
- Channel effect:
  - When the mode text came as an instruction message (bA, bD, aD, cD), the 1800000 pragma was kept
    in 26/40 runs.
  - When it came as a tool output (bS, the `SKILL.md` read) or inside the tool description (dC),
    it was kept in 0/20.
  - The cause is [inferred]. One candidate: the built-in `exec` description shows a short pragma
    example (`10000`), and in dC that example sits just before the mode text.
  - With n=10, bD 9/10 vs cD 5/10 is within noise.

| first workflow cell | n | root requests | root input tokens | max root context | `wait` calls | wall s | runs that messaged children | runs that ran shell during the workflow |
|---|---|---|---|---|---|---|---|---|
| blocked | 16 | 5.5 | 104,583 | 25,342 | 0 | 213 | 0 | 0 |
| yielded | 44 | 25 | 590,796 | 35,838 | 11 | 240 | 12 | 33 |

(medians; last two columns are counts). A yielded workflow costs the root **5.6x the input tokens**
for the same tasks, and hands it the turn. [verified-experiment]

**Root interference when yielded** (`interf.py`; counts calls between the cell and the last `wait`).
- **Its own commands.** 33/44 yielded runs ran shell commands while the children worked: 174
  direct `exec_command` calls and 79 `exec` cells across all runs. Mostly the root reproduced the
  children's findings itself.
- **Messages to children.** 12/44 runs messaged workflow children, 34 messages in total. 19 were
  direct `collaboration:send_message` function calls, whose bodies are opaque `pv_...` tokens in the
  trace. Readable examples from cell calls:
  - `g2_bS_T02`: "Root independently reproduced anonymous SQL credential extraction, ..." and
    "Other three reviews have finished. Please return your review now so adversarial synthesis ...";
  - `g2_bS_T10`: "Please finish verification from code and supplied reproducible reports; no further broad t...";
  - `g2_dC_T10`: "Please finalize your concise grounded review now if sufficient evidence collected; parent ...".
- These messages bypass the runtime and the journal, so a `runId` replay cannot reproduce them.
  [verified-experiment]
- **The run dir gets tidied away after the workflow.** The roots keep `git status` clean.
  - 45 runs used the in-repo default `.cxu/runs`:
    - 20 left it in place;
    - 9 moved it to `/tmp/...`;
    - 16 moved it under a renamed `mkdtemp` dir or deleted it. For example, `g2_dC_T01` copied
      `result.json` out, then ran `shutil.rmtree('.cxu')`. `g2_cD_T03` ran
      `shutil.move('.cxu', artifact_dir / 'workflow')`.
  - The other 15 runs (all of aD, plus 5) passed a custom `dir` outside the repo.
  - So in **25/45 (56%)** a later resume would not find the journal at its default path.
    [verified-experiment]

**Paste (a) corrupts the runtime.**
- The model has to re-emit 26.5 KB of source. 12 paste cells in 10 runs were compared with
  `difflib` against `runtime.js`. 3 were byte-exact: `aD_T02`, `aD_T09`, and `aD_T03`'s second cell.
  The other 9 differed in 2-7 lines.
- Harmless diffs: a shortened `pipeline()` error string (6 first cells; the only diff in T04 and
  T05).
- Harmful diffs, in 6/10 first cells:
  - sha256 round constants dropped or replaced (T01 dropped `0x12835b01`; T10 replaced 8 constants;
    T06 added a second `+ K256[t]`). The hash then is not sha256, so keys no longer match CC
    journals.
  - Validator bugs: T08 applies `minimum`/`maximum` to `.length`, and T07 drops the `maxItems`
    check.
  - T03: `catch (e) => {` gives `SyntaxError: Unexpected token '=>'`. The cell failed and the model
    re-pasted, exactly this time.
  - T01: `'mv -f ' + q(tmp) + ' ' + q(path)` became `'mv -f ' + q(path)`. That crashed with
    `Error: shell exit 1: mv: missing destination file operand after '/tmp/tasktrack-review-workflow/.../script.js'`.
    The second paste ran to completion, but it dropped a different sha256 constant (`0xb00327c8`).
- Net effect: only 5/10 aD runs finished on a correct runtime (T02, T03, T04, T05, T09). The other 5
  completed "successfully" on a broken hash (T01, T06, T10) or a broken validator (T07, T08).
- Cost: the paste cell is 28.7-31.1 K chars and a median 9,007 output tokens, against 657-1,186 for
  the loaders (about 10x). On top of that, a 30 KB mode text goes into every request.
  [verified-experiment]

Commands:
```
cd $S && python3 -I g2/agg.py               # both tables above (writes g2/agg.json)
python3 -I g2/yieldcheck.py g2_bA_T03        # blocked/yielded ground truth for the first workflow cell
python3 -I g2/interf.py g2_bS_T02            # root calls during/after the workflow, steering texts
python3 -I g2/childcheck.py $(ls runs | grep -E '^g2')   # 0 recursion in 533 children (66 matrix + 30 K runs)
```

**Adversarial re-run with new tasks and a new repo** (`/tmp/cxu-scratch-verify-codemode-runtime`, `$V`).
- Prompts: 12 substantive prompts (S01-S12) and 10 trivial or borderline ones (G01-G10), none of
  them from T00-T10, over `tasktrack` and a new Node repo `shopcart` (`$V/g2/tasks.json`).
- Mode text: the same `mode_b.md` shape, pointing at my copy of `runtime.js`.
- Runner: `bash $V/g2/one.sh <arm> <task>`; the skill arm used `one2.sh`.
- Scorer: `python3 -I $V/scripts/g2agg.py <arm>`, which reads the trace through `g2score.py`.
- "Moved/deleted" means the in-repo `.cxu/runs` was gone from the clone after the run.

| arm | binary, channel | substantive n | wf ran / own bootstrap | trivial solo | pragma kept at 1800000 | `yield_control()` | first wf cell blocked | blocked in every wf cell | root messaged wf children | in-repo run dir moved/deleted | root input, median: first cell blocked / yielded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D1 | 0.167.1, `developer_instructions` | 12 | 12 / 12 | 8/10 | 8/12 (4 x `1000`) | 4/12 | 5/12 | 3/12 | 3/12 | 9/11 (1 custom dir) | 178 K (n=5) / 580 K (n=7) = 3.3x |
| A2 | 0.167.2, `AGENTS.md` | 12 | 12 / 12 | - | 12/12 | 3/12 | 10/12 | 7/12 | 1/12 | 4/12 | 70 K (n=10) / 1.53 M (n=2) |
| S2 | 0.167.2, skill | 5 | 5 / 5 | 0/1 (G06) | 0/5 (5 x `1000`) | 0/5 | 0/5 | 0/5 | 3/5 | 2/3 (2 custom dirs) | - / 515 K (n=5) |
| TUI | 0.167.2 `--no-daemon`, `developer_instructions` | 1 | 1 / 1 | - | 0/1 (`1000`) | 0/1 | 0/1 | 0/1 | 0/1 | custom dir | - / 1.37 M |
| **all** | | **30** | **30 / 30** | **8/11** | 20/30 | 7/30 | 15/30 | 10/30 | 7/30 | 15/26 (58%) | **112 K (n=15) / 617 K (n=15) = 5.5x** |

All 40 `codex exec` runs exited 0, and the TUI run finished its turn. Every substantive run used the
loader. There were 0 native `spawn_agent`/`wait_agent`
calls and 0 recursion (no agent path deeper than `/root/<name>`) in any run. Mode text reached
the children: present in the first request of 28/28 children checked (D1 S01 and S12, A2 S01 and
S09, S2 S03). [verified-experiment]

What this adds to, or changes in, the matrix results:
- **Trivial controls over-trigger.** 2/10 *different* trivial prompts on D1 started a one-child
  workflow: G04 "Run the test suite and tell me if it passes." and G06 "Add a docstring to
  Store.complete.". G06 did the same on the skill arm. Those runs cost about 2x a solo answer: 80-102 K
  root input and 40-56 s, against a solo median of about 43 K and 6-24 s. Both D1 runs left a
  `.cxu/runs` dir in the clone. The matrix's 6/6 were all T00. [verified-experiment n=11]
- **Channel effect on the yield: confirmed.** The skill arm rewrote the pragma to `1000` in 5/5
  (0/15 kept, pooled with bS). The message channels kept it in 20/24 exec runs. AGENTS.md on
  0.167.2 blocked the first cell in 10/12, against 5/12 for `developer_instructions` on 0.167.1.
  Binary and channel are confounded there. The compaction session on `developer_instructions` +
  0.167.2 (below) also yielded in 2/3 workflow turns. [verified-experiment]
- **"Blocked" by first cell overstates containment.** In 5/15 first-cell-blocked runs (D1 S07 and
  S12, A2 S06, S07 and S08) the root launched a second or third workflow after the first. Every one
  of those later cells yielded, through `1000` or `yield_control()`. Those 5 runs cost 0.43-2.38 M
  root input. Only 10/30 runs blocked in *every* workflow cell (median 68 K). The matrix's
  `yieldcheck.py` scores only the first cell. [verified-experiment]
- **Cost ratio: confirmed pooled, arm-dependent.** Pooled over 30 runs, yielded/blocked root input is
  5.5x (the matrix had 5.6x). Per arm it was 3.3x on D1 and about 22x on A2 (with only 2 yielded
  runs). [verified-experiment n=30]
- **Root activity while yielded: confirmed, and more frequent.** `python3 -I $V/scripts/during.py
  <run>` counts the root's own inference outputs between the first workflow cell's
  `code_cell_started` and `code_cell_ended`. In 15/15 yielded runs the root made non-`wait` calls
  while the children worked, with direct `exec_command` in 12/15. 6/15 messaged workflow children
  in that window: D1 S06 and S08, S2 S03, S08 and S10, A2 S12. A first cell that blocked had no
  root calls inside it apart from the cell's own `exec` (5/5 checked: D1 S03 and S12, A2 S01, S06
  and S09). Examples:
  - `g2_D1_S06`: 27 `wait`, 6 `exec_command`, 1 `send_message`;
  - `g2_A2_S12`: 29 `wait`, 7 `exec`, 4 `list_agents`, 3 `send_message`.

  [verified-experiment]
- **Run-dir tidy: confirmed at about the same rate, but arm-dependent.** 15/26 default-dir runs
  moved or deleted `.cxu/runs` (58%; the matrix had 56%). D1 did so in 9/11, A2 in 4/12. Example:
  `g2_D1_S01` ran `shutil.move('.cxu', artifacts / 'workflow')`. [verified-experiment]

### 2.5 G2 after forced compaction

**Method.** `bash $S/g2/ksess.sh <arm> <idx> <task>...` runs one multi-turn session:
- turn 1 is `codex exec`;
- turns 2-4 are `codex exec resume <thread_id>` in the same clone;
- every turn adds `-c model_auto_compact_token_limit=20000`.

Setup:
- Queues `g2/kq1.txt` (T05, T01, T09, T10) and `g2/kq2a.txt` (T08, T02, T06, T07) ran one session
  per channel arm: bS, bA, bD, dC. aD and cD use the same channel as bD.
- Time box: the bA2 session was stopped after turn 2. Its turn 3 was killed at start and excluded.
- Scoring:
  - `python3 -I $S/g2/kagg.py` aggregates per arm (output in `$S/g2/kagg_final.txt`);
  - `kscore.py` scores each turn;
  - `ksurv.py` checks every root request for the marker "codex-ultra mode is ON";
  - `yieldcheck.py` gives blocked/yielded.

| arm | turns (sessions) | turn 1 ran wf | turns 2+ ran wf | root compactions total [per turn] | root requests after a compaction | requests without the mode text | where the mode text sits | blocked | FINAL_ANSWER carried into next turn |
|---|---|---|---|---|---|---|---|---|---|
| bS (skill) | 8 (2) | 2/2 | 6/6 | 49 [2-12] | 233 | 0/261 | developer message (skills list) | 0/8 | 2 turns |
| bA (AGENTS.md) | 6 (2) | 2/2 | 4/4 | 45 [1-19] | 162 | 0/185 | user-instructions message | 2/6 | 0 |
| bD (developer_instructions) | 8 (2) | 2/2 | 6/6 | 49 [1-14] | 202 | 0/231 | developer message | 3/8 | 0 |
| dC (exec description) | 8 (2) | 2/2 | 6/6 | 47 [1-15] | 228 | 0/260 | `tools` | 0/8 | 0 |

Results [verified-experiment, n=30 turns in 8 sessions]:
- **Compliance survives compaction.** 30/30 turns ran a workflow with the loader, including 22/22
  turns that started after 1-19 compactions. There were 0 native spawns.
  - 29/30 turns wrote `result.json`.
  - The exception, `g2K_bA2_t1` (rc 1), was infrastructure, not compliance. Its workflow ran with
    5 children, but the turn ended on
    `Error running remote compact task: stream disconnected before completion: stream closed before response.completed`.
- **The mode text never left the context.** It was present in 937/937 root requests, 825 of them
  after a compaction within the same turn:
  - 677 times in an input message;
  - 260 times in `tools`.

  These channels are rebuilt into each request's prefix after compaction. Hook-injected text
  behaves differently: report 12 shows `/compact` drops it until `SessionStart{compact}`
  re-injects it.
- **Skill re-read.** bS read `SKILL.md` again in 8/8 turns. Only the skill's *description*
  survives in the skills list; the body has to be fetched each time.
- **Yield and interference are unchanged:**
  - 5/30 turns blocked (bA 2/6, bD 3/8, bS 0/8, dC 0/8);
  - 11/30 turns messaged workflow children;
  - 170/170 child finals were `RESULT_FILE` lines;
  - 0/177 children recursed.
- **FINAL_ANSWER items.** Those that arrived before a compaction were gone afterwards (§2.3). Two
  turns started with one from the previous turn still in the tail (`g2K_bS1_t4`, `g2K_bS2_t4`).

**Adversarial re-run** (`$V`, 0.167.2, `model_auto_compact_token_limit=40000`, new prompts, trivial
turns mixed in). `LIM=40000 bash $V/g2/ksess.sh K1 D2 tasktrack S06 G05 S03 S04` (mode text in
`developer_instructions`) and `... K2 A2 shopcart S12 G10 S09 S10` (`AGENTS.md`). Scored with
`python3 -I $V/scripts/kcheck.py k_K1_t1 ... k_K2_t4`:

| turn | task | root compactions | requests (after a compaction) | mode text missing | wf / pragma / first cell | FINAL_ANSWERs before -> kept, per compaction | FINAL_ANSWERs in the turn's first request |
|---|---|---|---|---|---|---|---|
| K1 t1 | S06 | 2 | 49 (28) | 0 | wf / `1000` / yielded | 6->0, 3->0 | 0 |
| K1 t2 | G05 (trivial) | 0 | 2 | 0 | solo | - | 0 |
| K1 t3 | S03 | 0 | 6 | 0 | wf / 1800000 / blocked | - | 0 |
| K1 t4 | S04 | 1 | 15 (14) | 0 | wf / 1800000 + `yield_control()` / yielded | 5->0 | 5 |
| K2 t1 | S12 | 1 | 5 (2) | 0 | wf / 1800000 / blocked | 10->0 | 0 |
| K2 t2 | G10 (trivial) | 0 | 4 | 0 | solo | - | 0 |
| K2 t3 | S09 | 2 | 50 (20) | 0 | wf / `1000` / yielded | 2->0, 3->0 | 0 |
| K2 t4 | S10 | 1 | 22 (14) | 0 | wf / `1000` / yielded | 1->0 | 1 |

All 8 turns had rc 0. [verified-experiment, n=8 turns, 2 sessions]
- **Compliance after compaction: confirmed.** 6/6 substantive turns ran a workflow with the loader,
  4 of them starting after an earlier compaction. Both trivial turns, also after a compaction,
  stayed solo. There were 0 native spawns.
- **The mode text was present in 153/153 root requests**, 78 of them after a compaction. Confirmed.
- **FINAL_ANSWERs: confirmed and generalised.** 7 compactions had 30 FINAL_ANSWERs before them and
  kept 0. FINAL_ANSWERs from a turn with no later compaction were carried into the next turn's
  first request in 2/6 follow-on turns: K1 t4 had t3's 5, and K2 t4 had 1.
- **New: the yield degrades after compaction on `AGENTS.md`.** K2 kept 1800000 and blocked in t1.
  It rewrote the pragma to `1000` in both post-compaction workflow turns (t3, t4), against 12/12
  kept in the single-turn A2 runs. This is n=2 and [inferred] as a compaction effect.

### 2.6 0.167.2 re-runs

| result | 0.167.1 | 0.167.2 |
|---|---|---|
| G3 step trace (`g3a` / `g3a_v2`) | as §2.2 | identical steps and error strings |
| CC differential keys (`ccd*` / `ccd*v2`, runId `wf_ccdiff02`) | 12 live / 7 live + 5 cached / 12 cached, CC-equal keys | same counts, CC-equal keys |
| G5 file mode N=10 (`g5f10` / `g5f10v2`) | +1123 tokens, 10x91-char payloads | +1124 tokens, 10x91-char payloads |

Command: `bash $S/scripts/v2batch.sh` (sets `BIN=` to the 0.167.2 binary). [verified-experiment]

---

## 3. Prototype

**Path:** `/tmp/cxu-scratch-codemode-runtime/proto/runtime.js` (`cxu-rt/0.3`, 425 lines, 26,497 bytes,
ASCII, no dependencies).

**Shape and loading.** The file is the body of an async function that returns
`{VERSION, run, main, brief, _test}`. A cell loads it with
`const cxu = await new (async () => {}).constructor(SRC)();`. `SRC` comes from:
- `exec_command cat` (strategy b);
- the MCP tool (c);
- or paste (a).

**API (CC-compatible).**
- `text(await cxu.main({ name, fn | script | scriptPath, args, runId?, dir?, concurrency?, pollMs?, model?, effort?, maxRepairs?, agentTimeoutMs?, resultFiles?, maxChars? }))`.
- Inside `fn` (or a CC-format script string with `export const meta`), the API is
  `agent(prompt,{schema,model,effort,label,phase})`, `parallel(thunks)`, `pipeline(items,...stages)`,
  `phase()`, `log()` and `args`.
- `main` returns a JSON string `{runId, ok, error, ms, counts, failures, resultPath, result}`, with
  `result` cut at 3000 chars. This is the only part that enters the root's context through the cell.

**Internals.** Each item maps to a CC behaviour or a Codex constraint:
- **sha256 in pure JS**, because the isolate has no `crypto` or `TextEncoder`. Keys use the CC
  formula `"v2:"+sha256(prev\0prompt\0canon(opts))`, where `canon` sorts the CC key fields
  (`schema, model, effort, isolation, agentType, disallowedTools, bashCommandClamp`). `label` and
  `phase` are not in the key.
- **Lanes.** Lane hashes are `fork`, `slot:i` and `join`. The isolate has no
  `AsyncLocalStorage`, so lanes use a global current lane plus a macrotask delivery queue. That
  emulates CC's "fork synchronously, then `await Y(0)`" ordering. It has the limitation in E5.
- **Spawning.** One shared poller calls `collaboration__list_agents` every `pollMs` (default 500).
  `wait_agent` is never used: it takes an exclusive lock, see reports 06/08. A concurrency gate
  (default 3) limits children. Each child is a
  `collaboration__spawn_agent({task_name, message, fork_turns:'none', model?, reasoning_effort?})`
  call, with `effort:'max'` mapped to `xhigh`.
- **Child frame.** CC's "computed task / no user authority / do not spawn sub-agents / final
  message is the return value" framing. With `schema`, it adds a "CRITICAL: ONLY a JSON value ...
  JSON Schema: ..." block.
- **Structured output.** The final message is parsed as raw JSON, with one surrounding code fence
  tolerated. A JSON-Schema subset validator checks it (type, properties, required,
  additionalProperties, items, enum, const, minimum/maximum, min/maxLength, min/maxItems, pattern,
  anyOf). Repair is
  `followup_task` with the validator error, up to `maxRepairs` (5). After that it returns `null`
  (CC rejects instead).
- **Failure handling.** An agent error, a thunk throw or a timeout (then `interrupt_agent`) all
  give `null` in that slot plus a `failures[]` entry. Eviction recovery and respawn work as §2.2.
- **Journal.** `<dir>/<runId>/journal.jsonl` is append-only and written via `exec_command` heredocs.
  Writes go through `.part`+`mv` chunks, because exec_command argv has a 128 KiB limit (E2BIG at
  140 KB). Record types are `launched`, `started`, `result` and `failed`, CC-shaped.
  - `runId` resume uses CC prefix semantics: the first miss in call order disables later lookups.
  - `script.js` and `result.json` sit beside the journal.
- **`resultFiles: true`.** The G5 convention: children write `<dir>/<runId>/out/<name>.out` and
  answer `RESULT_FILE <path>`. The runtime reads the file, so the message content does not matter.

**How to run:**
- Offline: `node $S/proto/unit.mjs` (PASS 20 FAIL 0) and `node $S/proto/lanecheck.mjs`.
- Live, as a tooling test: `RUN=sem1 H=$S/homes/rt WD=$S/ws scripts/run.sh "Call the exec tool exactly once with the JavaScript below as its input, verbatim ... $(cat cells/sem1.js)"`.
- Live, as a standing mode: put `g2/mode_b.md` in `developer_instructions`, as in `homes/g2d`, and
  give any real task. For example `bash $S/g2/one.sh bD T02`.

**What it proves:**
1. A CC-workflow-compatible runtime runs inside one Codex code-mode cell, using only built-in
   tools. Its cache keys and resume behaviour are byte-identical to Claude Code 2.1.323 on a
   nested parallel/pipeline script (E3).
2. Per-agent model/effort, schema validation and repair, the null-on-failure barrier, timeouts,
   eviction recovery and journal resume all work live (E2/E4, §2.2).
3. The root model writes such cells unprompted for real tasks under a standing instruction (§2.4).

**What it does not prove:**
- `isolation:'worktree'`, `agentType` and budgets are not implemented.
- The lanes diverge for non-agent awaits (E5).
- A live bad-then-good repair was not observed. (Adversarial pass: observed once when forced,
  rpD `repaired:1`; see E4.)
- The TUI and app-server were not tested here; report 09 covers code mode there. (Adversarial pass:
  one TUI run, 0.167.2 `--no-daemon`, mode text in `developer_instructions`. The root loaded the
  runtime and ran a 7-child workflow unprompted, so the standing mode works in the TUI. It
  shortened the pragma to `1000` and yielded, polled with 26 `wait`s, and used 1.37 M root input
  tokens over 8 min 17 s. The TUI shows every nested runtime `exec_command`, including journal
  heredocs and file reads, as a separate "Ran ..." entry, which is noisy. n=1.)

---

## 4. Implications for the architecture choice

### 4.1 The four options against this evidence

| option | what this report shows | verdict |
|---|---|---|
| **In-session code-mode runtime** (this prototype: a root `exec` cell drives native V2 sub-agents) | Works with built-in tools only [verified-experiment]. CC-identical keys and resume (E3) [verified-experiment]. Per-agent model/effort, schema repair, null barrier and eviction recovery all work live (E2/E4, §2.2) [verified-experiment]. Children share the root's prompt cache (79-90% cached input, §2.3) [verified-experiment]. The root ran it for 60/60 substantive tasks and 6/6 controls stayed solo, including after forced compaction (§2.4/§2.5) [verified-experiment]. (Adversarial pass: 30/30 more substantive runs. But only 8/11 different trivial prompts stayed solo.) But in 44/60 runs the root yielded and stayed live while it ran: it polled, re-investigated, messaged children and moved the run dir. It also receives every child's final message (§2.3) [verified-experiment]. | **Best fit for the interactive standing mode, if the root's side effects are contained** (§4.3). [inferred] |
| **MCP-hosted runtime** (the orchestrator runs inside an MCP server process) | An MCP server cannot call the session's `collaboration__*` tools, so its workers are separate `codex exec`/app-server threads [verified-source, report 11]. Report 11 shows these work. But they are not session sub-agents, so there is no `list_agents` visibility [verified-source, report 11]. There is also no shared prompt cache and no inherited approvals [inferred]. The call blocks under `tool_timeout_sec` (default 300 s), with no progress shown [verified-source, report 11]. | Use MCP as a **source/loader channel**: arm cD reached 10/10, like bS, bA and bD [verified-experiment]. Do not use it as the host. Host there only if you want the workflow out of the root's reach. [inferred] |
| **External driver** (an app-server or `codex exec` client outside the session) | Not tested here. Report 11: threads on one stdio app-server cost about 0.22 GB RSS for 10 workers, and `turn/start{toolOutput}` delivers a completion into an idle TUI thread in 9-14 ms. | Right for batch, CI and very long runs. It is not a mode of the user's session, so compliance is not an issue there, and neither is root interference. [inferred] |
| **Hybrid** | The in-session runtime is the engine. Delivery, re-injection and long-run escape hatches come from the other layers. | **Recommended**, see §4.3. [inferred] |

### 4.2 Bootstrap: use the loader (b); keep (d) in reserve

| strategy | compliance (n=10 each, §2.4) | cell cost | fidelity | operational cost | verdict |
|---|---|---|---|---|---|
| (a) paste | 10/10 | ~9.0 K output tokens per cell, plus 30 KB of mode text per request | 3/12 cells exact; 6/10 first cells semantically broken (hash, validator, syntax, journal write); 2/10 crashed | none | **Reject.** [verified-experiment] |
| (b) loader `exec_command cat` + `AsyncFunction` | bS 10, bA 10, bD 10, dC 10 | 657-1,186 tokens | the file itself, so CC-identical keys (E3) | a stable file path; one read-only `exec_command` per cell | **Use.** [verified-experiment] |
| (c) MCP `runtime_source` | 10/10 | 825 tokens | same as (b) | an `[mcp_servers]` entry, a process per session, `tools.mcp__...` naming | **Equivalent to (b).** Prefer it where a plugin ships an MCP server anyway, or where `exec_command` is restricted. [verified-experiment; the restriction case is inferred] |
| (d) exec-description override | 10/10 | 686 tokens | uses (b) | regenerate the whole `exec` description per Codex release (open question 9) | **Keep in reserve.** It is always in context: in `tools` of every root and child request, and through every compaction. But it never kept the long yield (0/10). [verified-experiment] |

- **The real choice is the delivery channel, not the bootstrap.**
- **`developer_instructions`** (in a profile) **or `AGENTS.md`** gave the only runs that kept the
  long yield (bA 10/10 pragma kept and 6/10 blocked; bD 9/10 and 5/10). They need no extra tool
  call. [verified-experiment]
- **A skill** works (10/10), but:
  - the root must read `SKILL.md` on every turn (10/10 runs; every compaction turn in §2.5);
  - it never kept the yield (0/10). (Adversarial pass: 0/5 more on 0.167.2, all `1000`, all yielded.)
- **Compaction does not change this.** Every channel survived forced compaction (§2.5), because
  the mode text is part of the per-request prefix (developer message, user-instructions message or
  `tools`), not of the compacted history. [verified-experiment]

### 4.3 Making it a standing mode (recipe implied by the data)

1. **Engine.** Ship `runtime.js` at a stable, versioned path, for example
   `$CODEX_HOME/cxu/runtime-<ver>.js` or a plugin directory. Load it with the one-line loader (b).
   Ship the MCP source tool (c) only if the package already has an MCP server.
   [verified-experiment for both loaders]
2. **Mode text.**
   - Put the text in `developer_instructions` of an `ultra` profile (`codex -p ultra`), or in
     `AGENTS.md`.
   - Report 12 covers turning it on and off, including a SessionStart hook.
   - Keep the sub-agent guard line: 0/533 children recursed. [verified-experiment]
   - Keep the copyable cell shape, which is what made 60/60 runs use the arm's bootstrap.
     [inferred]
3. **Run dir outside the worktree by default.**
   - Use for example `$CODEX_HOME/cxu/runs/<repo-hash>/<runId>`.
   - The root's own git tidy-up moved or deleted the in-repo `.cxu` in 25/45 runs, which breaks
     resume. [verified-experiment for the problem; inferred for the fix]
4. **`resultFiles: true` by default.** 348/348 G2 children and 50/50 G5 children complied. Root
   growth drops about 5x (§2.3). [verified-experiment] (Adversarial pass: 3.8-9x depending on N
   and answer length; marginal file-mode cost 57-84 tokens per child.)
5. **Concurrency gate below `max_concurrent_threads_per_session - 1`.** This leaves a slot for
   repair and reload followups (§2.2). [verified-experiment + verified-source] (Adversarial pass:
   a latency optimisation only. A gate of 4 over 2 child slots completed, and repaired, in 2/2
   runs.)
6. **Yield: blocking is cheaper and contained, but the model will not reliably hold it.** Only
   16/60 runs blocked, even with an explicit `1800000` pragma. (Adversarial pass: 15/30 first cells
   blocked, but only 10/30 runs blocked in every workflow cell.) Two options:
   - **(i) Make blocking stick.**
     - Add explicit rules to the mode text: "never change the pragma, never call
       `yield_control()`, no messages to workflow children, do not move the run dir".
     - Possibly add a `PreToolUse` deny on root `send_message`/`followup_task` to workflow paths,
       keyed on the runtime's fixed message markers (open question 1).
     - Untested.
   - **(ii) Embrace polling.**
     - Have the runtime `notify()` a compact progress line, so each `wait` is cheap and
       informative.
     - Tell the root that the workflow owns its children.
     - Untested.

   With either option, assume a long-running in-session workflow costs about 5.6x root input
   tokens when it yields (§2.4). [verified-experiment for the measurements; options inferred]
   (Adversarial pass: 5.5x pooled over 30 runs; 3.3x to about 22x per arm.)
7. **Long, batch or must-not-be-touched runs:** hand the same script to an external driver
   (report 11). The script format is CC's, and the journal is the same file, so a run can move
   between hosts. [inferred]

---

## 5. Open questions

1. **Containing the root while a workflow runs.**
   - Can a hook (`PreToolUse` on `collaboration__send_message`/`followup_task`) block the *root's*
     messages to workflow children but still allow the runtime's own nested calls from the cell?
   - Nested cell calls do fire `PreToolUse`, with `tool_name: "collaborationspawn_agent"` and
     similar (reports 06 and 09). But the root's interfering calls were also made from cells
     (§2.4), so the hook cannot tell the two apart by origin.
   - The runtime's messages carry fixed texts (the repair prompt and the "Repeat your previous
     final message" reload), so a marker-based deny is plausible. Not tested.
2. **Forcing a long yield.**
   - Is there a config or tool-description lever that keeps the model from shortening
     `yield_time_ms` (§2.4)?
   - Should the runtime instead accept polling, and `notify()` a compact progress line to make each
     `wait` cheap and informative?
3. **Cost and quality per task.**
   - This matrix measured *compliance*, not answer quality or total tokens per task against a solo
     baseline. The quality comparison (ultracode's raison d'etre) is still open.
4. **A live repair that succeeds** (bad JSON, then a valid answer from the same child) was never
   observed. The schema-first-time rate was 100% across the live schema agents seen.
   (Adversarial pass: observed once when forced, rpD. Unforced first-try validity was 15/15,
   including prompts that conflict with the schema. The open part is now how often repair is
   needed with real prompts, not whether it works.)
5. **Lane fidelity for non-agent awaits (E5).**
   - Expose `sleep`/`tools` wrappers inside `fn` that restore the lane.
   - Then re-run the E3 differential with such a script.
6. **Not implemented:** `isolation:'worktree'`, `agentType`, budgets, and a per-workflow
   concurrency share when several workflows run in one session (the cap
   `max_concurrent_threads_per_session` is session-wide).
7. **Compaction at realistic limits.** The 20 K limit forced 1-19 root compactions per turn (190 in 30 turns). The open
   question is whether the default limit, with real context sizes, changes the post-compaction
   compliance in §2.5. (Adversarial pass: a 40 K limit gave 0-2 compactions per turn. Compliance
   held in 6/6 substantive turns and 2/2 trivial ones, but `AGENTS.md` lost the long pragma after
   compaction in 2/2 turns.)
8. **Other root models.** Only `gpt-6.1-sol` was the root. Compliance with smaller models, or with a
   different `model_reasoning_effort`, is unmeasured.
9. **Description override (d) maintenance.**
   - The override replaces the whole built-in `exec` description in a model catalog, so it must be
     regenerated when Codex changes that text.
   - Does the catalog route survive a managed daemon auto-update (report 12)?

---

## Verification (adversarial pass)

**Scope.** An independent re-test of the load-bearing G2/G3/G5 claims, done on 2026-11-13. I wrote
my own cells, tasks and scripts and did not reuse the investigator's cells or scorers.
- Work dir: `/tmp/cxu-scratch-verify-codemode-runtime/`, called `$V` below.
- Every `CODEX_HOME` under `$V/homes/*` is a copy of `~/.codex/config.toml` with
  `[mcp_servers.*]`/`[hooks.*]` removed and `features.memories = false`. There is no `hooks.json`
  and no hooks.
- `codex exec` only. The TUI ran with `--no-daemon`, and no daemon or app-server client was used.
- Binaries: 0.167.1 (`codex`) and 0.167.2 (`$B2` = the managed `.../0.167.2-x86_64-unknown-linux-musl/bin/codex`).
- Root `gpt-6.1-sol` in code mode (`$V/catalogs/cm.json`). Children were `gpt-6.1-terra`/low in my
  cells, and inherited the root model in the G2 runs.
- G2 repos: `tasktrack` (a copy of `$S/repo`) and a new Node repo `shopcart` (cart, coupons, money
  rounding, inventory, HTTP server) with planted bugs.
- The 22 new prompts are in `$V/g2/tasks.json`: 12 substantive (S01-S12), and 10 trivial or
  borderline (G01-G10).
- Scorers, all trace-based: `$V/scripts/tr.py`, `g2score.py`, `g2agg.py`, `kcheck.py`, `cellout.py`.

Each checked claim is listed with its verdict, then the evidence (n, command, output).

### G3 - followup_task to an LRU-unloaded child

Cell `$V/cells/v3.js`, home `g3` (`max_concurrent_threads_per_session = 2`), run as
`RUN=v3_r1 H=$V/homes/g3 WD=$V/ws TMO=900 scripts/run.sh "<call exec once with v3.js verbatim>"`.
`v3_r2v2` is the same on `$B2`, and both runs had rc 0. Output via `python3 -I scripts/cellout.py runs/v3_r1`
(t in seconds; `<R>` is a per-run random token):
```
  5.3 spawn_b                     {"task_name": "/root/b"}                 # evicts idle a
  5.3 list_after_spawn_b          [["/root","running"],["/root/b","running"]]
  8.2 send_msg_a_evicted          ""
 23.2 list_15s_after_send         [["/root","running"],["/root/b",{"completed":"OK-B"}]]   # a still absent
 23.2 followup_a_evicted          ""
 23.2 list_after_followup         [["/root","running"],["/root/a","running"]]
 26.5 a_reloaded_answer           {"completed":"{\"token\":\"KIWI-E0A9F\",\"bytes\":412,\"notes\":[\"NOTE-E0A9F: the meeting moved to Thursday.\", ...
 28.9 c_first                     {"completed":"DRAFT"}   -> parse error
 28.9 spawn_d                     (evicts c)
 31.4 followup_c_repair           ""
 33.8 c_repaired_parse            {"n": 4}                                  # 0.167.2: {"n":7}
 41.2 list_e1_evicted             ["/root","/root/xe1"]
281.6 repeat_e1                   {"origLen":1389,"repLen":1389,"identical":true,"timeout":true}
533.8 followup_a_while_g_busy:ERR "collab tool failed: agent thread limit reached"
533.8 spawn_h_while_g_busy:ERR    "collab spawn failed: agent thread limit reached"
533.9 send_msg_a_while_g_busy     ""                                        # succeeds without a slot
```

| claim | verdict | evidence |
|---|---|---|
| `followup_task` reloads an evicted child, with its history intact | **confirmed** [verified-experiment n=2, 0.167.1 + 0.167.2] | the reloaded child returned its first-task token `KIWI-<R>` and byte count `412` |
| `list_agents` omits evicted children; `send_message` only queues mail | **confirmed, with an addition** [verified-experiment n=2] | still absent 15 s after `send_message`. **New:** the queued text is delivered at the next reload (`notes` contains `NOTE-<R>...`), and `send_message` needs no free slot |
| failures are capacity (`agent thread limit reached`), not reachability | **confirmed** [verified-experiment n=2] | identical error strings for `followup_task` and `spawn_agent` on both binaries |
| "Repeat your previous final message verbatim" recovers the answer | **confirmed, with a caveat** [verified-experiment n=4] | 4/4 byte-identical repeats (1389, 1427, 1340, 1505 chars), checked against the child inference outputs in the trace. A poller that waits for a *changed* status never sees an identical repeat finish (`timeout:true` above). `runtime.js` is not affected, because it waits with `prev=null` (`proto/runtime.js` `waitTerminal`) [verified-source] |
| keep concurrency below `max-1`, or repair followups can deadlock | **corrected: no deadlock** [verified-experiment n=2] | `rpB.js` and `rpD.js`, home `rp3` (threads 3, so 2 child slots), `concurrency: 4`, both rc 0 and `ok:true`. rpD on 0.167.2: `"agents":4,"repaired":1,"repairTurns":1,"failed":0`. `withSlotRetry` and eviction absorb the overflow; the rule only saves latency |
| a live bad-then-good repair was never observed (E4, §3, open question 4) | **corrected** [verified-experiment] | through `runtime.js`: rpD `repaired:1`, n=1, forced by a flag-file `DRAFT` first reply. Through a hand-written followup on an *evicted* child: `{"n":4}` / `{"n":7}` (n=2). Unforced first-try schema validity was 15/15, including prompts that conflict with the schema (rpC, 0.167.1: `maxLength: 60` vs "three full sentences", `enum ['PASS','FAIL']` vs "lowercase", `minItems: 5` vs "up to 3") |
| an interrupted child produces no FINAL_ANSWER | **new** [verified-source] | `core/src/session_prefix.rs:34`: `PendingInit \| Running \| Interrupted => return None` |

### G5 - root context growth and FINAL_ANSWER

My own fan-out cell, `$V/cells/g5tmpl.js`:
- pragma `{"yield_time_ms": 1500000, "max_output_tokens": 4000}`, so the cell blocks;
- N reviewers over `tasktrack`/`shopcart` files, `concurrency 10`, home `g5` (threads 32), terra/low;
- polling with `list_agents`; it does not use `runtime.js`;
- three modes: `verbose` (full review as the final message), `file` (writes `$V/g5out/<TAG>/rI.md`
  and answers `RESULT_FILE <path>`) and `json` (answers `{"file":...,"findings":n}`).

Root input tokens per root request, with FINAL_ANSWER count and first index, and the index of the
exec `custom_tool_call_output`:
```
g5_v10  12077[FA0] 18416[FA10@9 ctco@8]      # 0.167.1 verbose N=10
g5_f10  12077[FA0] 13734[FA10@9 ctco@8]      # 0.167.1 file    N=10
g5_v30  12077[FA0] 28952[FA30@9 ctco@8]      # 0.167.1 verbose N=30
g5_f30  12077[FA0] 14875[FA30@9 ctco@8]      # 0.167.1 file    N=30
g5_j30  12077[FA0] 15086[FA30@9 ctco@8]      # 0.167.1 json    N=30
g5_f30b 12078[FA0] 14908[FA30@9 ctco@8]      # 0.167.2 file    N=30
g5_v30b 12078[FA0] 28992[FA30@9 ctco@8]      # 0.167.2 verbose N=30
```

| claim | verdict | evidence |
|---|---|---|
| every child's final message lands in the root history, untruncated, right after the blocking cell's output | **confirmed** [verified-experiment n=7 runs, 160 children] | FA at index 9 onward, after `ctco@8`, in 7/7 runs. Summed payload chars equal the summed child final texts, for example `v30` 66,749 and `v30b` 66,896 chars |
| growth is linear: ~93-112 tokens/child in file mode, ~510-545 verbose | **corrected** [verified-experiment] | those figures are total/N and include the fixed cost of the exec call. The marginal from the report's own table is (2802-1123)/20 = **84**/child (file) and **493** (verbose). Mine: (14875-13734)/20 = **57** (68-char path), 64 (80-char JSON), (28952-18416)/20 = **527** verbose. Fixed cost ≈ 1,090 tokens |
| file mode cuts root growth 4.9-5.5x | **corrected: config-dependent** [verified-experiment] | 3.8x at N=10 (6339/1657), 6.0x at N=30 (16875/2798), about 9x at the margin |
| the short-final-answer convention holds (50/50) | **confirmed** [verified-experiment n=160] | `format_ok` 10/10 or 30/30 in all 7 runs, across file, JSON and verbose formats |
| children share the root's `prompt_cache_key` | **confirmed** [verified-experiment n=7] | 1 key per run. Child input was 72-88% cached |
| compaction drops FINAL_ANSWER items | **confirmed** [verified-source; verified-experiment, see the compaction rows below] | `compact_remote_v2.rs:553-560` (`is_completion` excluded from retention) and `compact.rs:625-632` (`is_real_user_or_agent_message` returns false for FINAL_ANSWER) |
| 0.167.2 behaves the same | **confirmed** [verified-experiment] | `f30b`/`v30b` are within 1% of `f30`/`v30` |

### Runtime prerequisites

| claim | verdict | evidence |
|---|---|---|
| the isolate has no `require`, `crypto`, `TextEncoder`, `AsyncLocalStorage` or `process`, but `eval`, `Function` and `AsyncFunction` work, so the loader `new (async()=>{}).constructor(SRC)()` runs `runtime.js` | **confirmed on both binaries** [verified-experiment n=2] | `cells/probe_eval.js` (runs `probe_eval`, `probe_eval_v2`, rc 0). The `cat` returned 26,497 chars and `VERSION` `cxu-rt/0.3` |

### G2 - bootstrap compliance, yield, interference, compaction

Runs:
- `bash $V/g2/one.sh <D1|A2> <task>` through `P=4 bash $V/g2/runq.sh $V/g2/q1.txt`, and
  `bash $V/g2/one2.sh S2 <task>` for the skill arm;
- one fresh clone per run (`$V/g2/w/<arm>_<task>`), time box 1500 s, 2-4 concurrent;
- homes: `d1` (`developer_instructions` = my `mode_b.md`), `n1` (no instructions; `AGENTS.md`
  committed into the clone) and `s1` (`skills/codex-ultra/SKILL.md` carrying the same body);
- the TUI run was `tmux` session `cxu-verifycm-1`: `$B2 --no-daemon` in a `shopcart` clone
  (`$V/g2/w/TUI_S11`, home `d1`). The prompt typed in was "Audit src/cart.js and src/money.js for
  rounding and coupon-stacking bugs, fix what you find, and add regression tests." The run is scored
  as `g2_TUI_S11`, a symlink to `runs/tui1`, but the prompt is not S11.

Aggregates (`cd $V/scripts && python3 -I g2agg.py D1`, then `A2`, then `S2`), abridged:
```
arm D1 S n 12 done 12 rc0 12
 wf 12 boot 12
 pragma1800000 ['S01','S03','S04','S06','S07','S08','S10','S12'] other [('S02',1000),('S05',1000),('S09',1000),('S11',1000)]
 yield_control ['S01','S06','S07','S08']
 blocked(first wf cell completed) ['S03','S04','S07','S10','S12'] yielded ['S01','S02','S05','S06','S08','S09','S11']
 n_wf>1 [('S07',3),('S12',3)]
 root send_message to children [('S06',1),('S08',2),('S12',2)]
 default dir moved/deleted ['S01','S02','S03','S04','S06','S07','S08','S09','S12'] left ['S10','S11']
 root_in blocked [73349,112265,177704,1006307,2380497] median 177704 | yielded [182680,...,1253493] median 579675
G n 10 solo ['G01','G02','G03','G05','G07','G08','G09','G10'] wf [('G04',1),('G06',1)]
arm A2 S n 12 done 12 rc0 12
 wf 12 boot 12
 pragma1800000 [all 12] other []
 yield_control ['S03','S06','S12']
 blocked(first wf cell completed) [10 runs] yielded ['S03','S12']
 n_wf>1 [('S06',3),('S07',2),('S08',2)]
 root send_message to children [('S12',3)]
 default dir moved/deleted ['S01','S02','S03','S12'] left [8 runs]
 root_in blocked [...] median 69962.5 | yielded [1428738,1621868] median 1525303.0
arm S2 S n 5 done 5 rc0 5
 wf 5 boot 5
 pragma1800000 [] other [('S03',1000),('S05',1000),('S08',1000),('S10',1000),('S11',1000)]
 blocked(first wf cell completed) [] yielded ['S03','S05','S08','S10','S11']
 root send_message to children [('S03',3),('S08',1),('S10',1)]
G n 1 solo [] wf [('G06',1)]
```
Pooled over the 30 substantive runs (`tr.summarize` per run): first cell blocked 15, median root
input 112,265; yielded 15, median 616,692; ratio 5.5. All workflow cells blocked: 10, median 68,358.

| claim | verdict | evidence |
|---|---|---|
| the root runs a workflow, with the arm's bootstrap, on every substantive task (60/60) | **confirmed** [verified-experiment n=30, plus 6 compaction turns] | 12/12 D1, 12/12 A2, 5/5 S2, 1/1 TUI; new prompts and a new repo; 0.167.1 and 0.167.2 |
| trivial controls stay solo (6/6) | **corrected** [verified-experiment n=11] | the 6 were one prompt. 8/10 different trivial prompts stayed solo on D1. G04 and G06 started a 1-child workflow, and G06 did so again on S2. That is about 2x the solo cost (80-102 K vs a median of about 43 K root input) and leaves `.cxu/runs` in the clone |
| 0 native spawns; 0/533 children recursed | **confirmed, with an addition** [verified-experiment n=30] | 0 native `spawn_agent`/`wait_agent`; no agent path deeper than `/root/<name>` (`natdetail.py`). Root-level `send_message` *function calls* to workflow children occurred in D1 S06, S08 and S12, A2 S12 and S2 S03 |
| the mode text reaches children in every channel | **confirmed** [verified-experiment n=28 children] | in the first request of 28/28 children, across 5 runs and 3 channels |
| skill/description channels never keep the yield; message channels keep the pragma in 26/40 | **confirmed** [verified-experiment] | skill 0/5 (all `1000`). `developer_instructions` 8/12 on 0.167.1, `AGENTS.md` 12/12 on 0.167.2 |
| 16/60 blocked; the yielded runs cost 5.6x the root input | **confirmed pooled, with a caveat** [verified-experiment n=30] | first cell blocked 15/30, and 5.5x pooled. Per arm, 3.3x (D1) to about 22x (A2, 2 yielded). The caveat: 5/15 first-cell-blocked runs launched more workflows whose cells all yielded (0.43-2.38 M root input). Only 10/30 blocked throughout |
| while yielded, the root runs its own commands (33/44) and messages children (12/44) | **confirmed** [verified-experiment n=15 yielded] | `during.py`: non-`wait` root calls during the first workflow cell in 15/15, `exec_command` in 12/15, messages to children in 6/15. 0 root calls inside a blocked first cell (5/5) |
| 25/45 roots move or delete the in-repo run dir | **confirmed, arm-dependent** [verified-experiment n=26] | 15/26 (58%): D1 9/11, A2 4/12, S2 2/3 |
| the skill body must be re-read (`SKILL.md` read on every turn) | **confirmed** [verified-experiment n=6] | a `SKILL.md` read appeared in the root's calls before the workflow cell in all S2 runs |
| compliance survives forced compaction (30/30); mode text in 937/937 requests | **confirmed at a 40 K limit on 0.167.2** [verified-experiment n=8 turns] | 6/6 substantive turns ran a workflow (4 after an earlier compaction); 2/2 trivial turns stayed solo; mode text in 153/153 root requests (78 after a compaction). **New:** `AGENTS.md` rewrote the pragma to `1000` in 2/2 post-compaction workflow turns (K2 t3, t4) |
| compaction drops FINAL_ANSWERs that arrived before it | **confirmed** [verified-experiment n=7 compactions] | 30 FINAL_ANSWERs before, 0 kept (`kcheck.py` `fa_before_vs_kept_per_comp`). FINAL_ANSWERs with no later compaction carried into the next turn in 2/6 cases |
| the standing mode works in the TUI | **new, n=1** [verified-experiment] | 0.167.2 `--no-daemon`: a 7-child workflow unprompted, `1000`, yielded, 26 `wait`s, 1.37 M root input, 8 min 17 s, 20 tests passing at the end (`pane_final.txt`) |

### Not re-run (unverifiable in this pass)

- E1, the offline unit suite of `runtime.js`. I did not run the investigator's test harness.
- E3, the CC 2.1.323 byte-for-byte key differential. The runtime only ran live.
- E5, the lane-divergence finding for non-agent awaits.
- Arm aD's paste corruption (12 paste cells, sha256/validator damage).
- The MCP bootstrap arm cD, and the description-override arm dC. Neither was re-run.
- The 937/937 mode-text count at the 20 K limit. That was re-tested at 40 K only.
- The "518/518 G2 children answered `RESULT_FILE`" count. It was not re-counted on my G2 runs; the
  G5 convention was re-tested instead (160/160).
- `g2_cD_T02`'s time-box failure, and the `remote compact` stream disconnect in `g2K_bA2_t1`.

**Overall.** The mechanism claims hold on both binaries, with new prompts and a new repo:
- the loader and isolate prerequisites;
- `followup_task` reload of an evicted child;
- FINAL_ANSWER placement and the compaction drop;
- compliance, including after compaction;
- the skill channel's yield loss.

The pass corrected these quantitative and generality claims:
- trivial-prompt over-triggering (about 20%, not 0%);
- per-child growth (57-84 marginal, not 93-112) and the file-mode saving (3.8-9x, not 4.9-5.5x);
- the concurrency deadlock rule (latency only);
- "live repair never observed" (observed);
- the first-cell blocked metric, which overstates containment;
- the post-compaction pragma drop on `AGENTS.md`, which is new.
