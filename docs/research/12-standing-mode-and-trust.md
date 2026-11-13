# 12 - Standing ultra mode via hooks, and hook trust without bypass (G7)

Round 2, 2026-11-13. Codex CLI 0.167.1 (`codex` on PATH) plus the managed 0.167.2 binary
(`~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`, run
only against scratch homes). Model `global.openai.gpt-6.1-sol` on Bedrock, V2 multi-agent. Source
is read from `/tmp/cxu-src/codex/codex-rs`, read-only.

All homes, repos, logs and prototypes are under `/tmp/cxu-scratch-standing-mode/`, called `$P`
below. Every scratch `CODEX_HOME` is a copy of `~/.codex/config.toml` with these changes:
- `[mcp_servers.*]` and `[hooks.*]` removed;
- `features.memories=false`;
- the scratch repo trusted.
No home uses `--dangerously-bypass-hook-trust`. Tags: `[verified-experiment]`,
`[verified-source]`, `[inferred]`. `n` is the number of independent runs.

---

## 1. TL;DR

1. **G7 is solved: hooks can be trusted without `--dangerously-bypass-hook-trust` by computing
   the trust hashes offline.**
   - There are two hash families, both re-implemented in Python and matched byte-for-byte against
     what the TUI's "trust" writes:
     - **Declaration hash.** Used for config.toml/hooks.json hooks: 13/13 rows, including 6 of the
       user's real agentmemory rows read (not modified) from `~/.codex`.
     - **Declaration plus bundle content hash.** Used for plugin hooks: 3/3 rows on 0.0.1 and
       again on 0.0.2.
   - With the computed `[hooks.state]` rows written to config, the hooks ran with no dialog and
     no bypass in `codex exec` and in a TUI attached to a scratch app-server daemon. The daemon
     was 0.167.1, then auto-updated to 0.167.2. [verified-experiment; the auto-update was n=1
     and not reproduced by the verifier, whose scratch TUI attached to a 0.167.2 daemon directly]
   - Verifier: an independent re-implementation matched 9/9 deliberately odd variants on both
     binaries, plus 3/3 plugin rows and the user's 6/6. One gap: `mcp_tool` handlers with
     numeric `input` values hash as `{"$serde_json::private::Number":"<text>"}` (serde_json
     `arbitrary_precision`). `hookhash.py` hashes the raw number and would produce a wrong
     hash for such a hook. codex-ultra's own command hooks are not affected. [verified-experiment]
2. **Coexistence with agentmemory works without touching its `hooks.json`.**
   - Both hooks run and both contexts reach the model.
   - Putting codex-ultra in `[hooks]` tables of the same config.toml layer causes the startup
     warning "loading hooks from both …/hooks.json and …/config.toml; prefer a single
     representation for this layer".
   - Packaging codex-ultra as a **plugin** avoids that warning. exec reported 0 error items.
     [verified-experiment]
3. **A CC-ultracode-equivalent standing mode works with three hooks plus a skill.**
   - `SessionStart` (startup/resume/clear/compact/fork) injects the full reminder plus the skill
     once per context window.
   - `UserPromptSubmit` handles the typed toggles: it blocks them, so they cost 0 model tokens,
     but their context is still recorded. It also handles the one-turn `ultracode` keyword, a
     sparse reminder (the period is `SPARSE_N + 1` real prompts, so the 11th, 22nd, … after
     enter at the default N=10), and a one-shot exit reminder.
   - A hook on the same layer that adds UPS context (agentmemory) also gets its context
     recorded on blocked toggle turns. [verified-experiment, verifier]
   - `SubagentStart` gives children their own text.
   - Per-session state is a JSON file keyed by `session_id`.
   - It survives compaction and `exec resume`, and behaves the same in TUI and exec.
     [verified-experiment]
4. **Toggle UX: one typed toggle grammar works everywhere, and the mode lives in hooks, not a profile.**
   - Typed `ultra on|off|status` and `$ultra on|off` work in the TUI and exec, and give
     "• Blocked by hook └ codex-ultra: ultra mode ON for this session".
   - Picking the skill from the `$` popup with Tab inserts `$ultra ` (trailing space), so the UPS
     sees `'$ultra  off'` with two spaces. The `\s+` regex still blocks it. A blocked `$ultra`
     mention does **not** inject the skill body; it is injected only when the model is
     actually called. [verified-experiment, verifier, 0.167.2 TUI]
   - `[tui.presets]` bound to `alt-u` gives a two-key toggle.
   - A plugin skill shows in the `$` popup as "ultra (codex-ultra) [Skill]".
   - `-p/--profile` **detaches the TUI from the daemon** ("Running without the shared background
     server: --profile requires embedded mode."). Profiles are therefore a poor mode switch.
     [verified-experiment]
5. **Mode-on reliably triggers fan-out; the exact skeleton depends on the task** (a vs b, n=5
   each, same task and effort; verifier replication on a different task, 16 more on/off runs).
   - Off: 0 sub-agents in 5/5 runs. On: 5 sub-agents in 5/5 runs, every time 3 reviewers plus a
     verifier plus a completeness critic, all `fork_turns="none"`, which is the skill's pattern.
   - **Verifier replication** (a dead-code task in a different repo, see Verification, claim 8): off
     0/8 runs spawned, on 8/8 spawned, every time with `fork_turns="none"`. But it used 3-4
     agents, not 5. A verifier or critic was present in 7/8 runs, and the full "3 reviewers plus
     verifier plus critic" skeleton appeared in **0/8**. The skeleton is not fixed.
   - Cost: median wall time 49 s off vs 130 s on (2.7x). Cumulative tokens 42k vs 397k (9.5x).
     In the replication it was 2.4x time and 5.9-7.0x tokens. Read the cost as roughly 2-3x
     time and 6-10x tokens, depending on the task.
   - Recall was 10/10 planted bugs in every run, so this task shows **no quality gain** (ceiling
     effect). In the replication recall was 7/7 in all 21 runs, again at ceiling.
   - Exact two-sided p for the separation is 2/252 ≈ 0.008. In the replication's 8 vs 8
     (0.167.1 and 0.167.2 together) the spawn/no-spawn separation gives 2/12870 ≈ 0.00016.
     [verified-experiment]
6. **`model_reasoning_effort="ultra"` alone (c, n=5) gives fan-out but not the structure.**
   - 2-3 sub-agents, `fork_turns` omitted, so the default full-history fork. No verifier or
     critic in 0/5 runs. Median 84 s and 173k tokens.
   - Ultra effort plus mode-on (d, n=5) gives the same 5-agent structure as b, but slower:
     median 168 s, 386k tokens.
   - Effort and mode are orthogonal; the mode is what adds verify/critic. [verified-experiment]
   - Verifier replication (dead-code task, n=5): ultra effort alone spawned 1-2 agents
     (1,1,1,1,2), with `fork_turns` omitted 5/5. 3/5 runs spawned a single "independent_audit"
     second pass, a cross-check that this report's own name metric (`*verif*`/`*audit*`) would
     count as a verifier. 0/5 spawned a critic. So "no verifier" does not generalize, while
     "no critic without the mode" held (0/5 vs 6/8 on). d (ultra plus mode) was not re-run.
     [verified-experiment, verifier]
7. **No grandchildren appeared in any run, so the SubagentStart CHILD text was never needed.**
   - That covers 82 sub-agents (25+14+25+3+3+12) over conditions b/c/d/f/g/h, and every child received the CHILD
     text where installed.
   - Forked children (`fork_turns="all"`) inherit the root's FULL reminder. Codex then re-emits
     its own `<multi_agent_mode>` text *after* the fork marker, which overrides it at default
     effort.
   - Under ultra effort, children get Codex's proactive text ("no matter if you are root or
     subagent"). Even without CHILD (h, n=3, 12 children) none spawned.
   - CHILD is cheap insurance, not shown to be necessary. [verified-experiment + verified-source]
   - Verifier: 31 more children (16 under mode on, 6 under ultra effort, 9 under mode on with
     0.167.2) had 0 grandchild spawns. The root's `session_id` was carried in 31/31
     SubagentStart events, and a child UPS fired 0 times. "Overrides" is an inference from
     message order: in a forked child under ultra effort the order after the fork marker is
     `<multi_agent_role>` 2453 chars, then Codex's `<multi_agent_mode>` 520, then CHILD 272.
     In the **root**, Codex's own 271-char "Do not spawn sub-agents unless…" `<multi_agent_mode>`
     comes *before* the hook's FULL. FULL wins only because it is later and explicitly cancels
     "any earlier developer instruction". [verified-experiment, verifier]
8. **The memory-consolidation agent is filtered.** It is detected by `transcript_path == null`
   plus cwd basename `memories`/`memories_v2`. Both of its events (SessionStart and UPS) were
   skipped live (n=1; the verifier added n=3 more: 2 on 0.167.1 and 1 on 0.167.2, all
   `memories_v2`, all skipped). The consolidation agent ran only on the first exec in a home
   that had un-consolidated rollouts. Later execs in the same home did not start it.
   [verified-experiment]
9. **Plugin packaging works, but updates are fragile.**
   - A local marketplace delivers skill, hooks and MCP together.
   - `codex plugin add` again replaces the cache dir. The content hash changes, so:
     - (a) in a running TUI the next hook fails, shown as "• Hook failed └ plugin contents
       changed; hook approval required", and the prompt still goes to the model. The mode
       silently turns off (fail-open).
     - (b) the next TUI start shows the review dialog with "modified" and no diff.
     - (c) exec skips the hooks silently.
   - Re-writing `trusted_content_hash` from `plughash.py` restores it with no dialog.
     [verified-experiment]
   - **Verifier: "fail-open" is worse than "silently off".** The plugin's skill loads whether or
     not its hooks are trusted. When the hooks are skipped, the toggle text reaches the model,
     and the model acts it out:
     - An untrusted plugin plus exec `ultra on` gave "Ultra mode is on. I'll use parallel agents…"
       (18k tokens). This is a **fake confirmation**: no hook ran, and no state was written.
     - In a running TUI after the update, an unblocked `ultra off` made the model read
       `ultra_hook.py` and write the PLUGIN_DATA state file itself (n=1).
     - exec `ultra status` after the update was answered by the model (57-66k input tokens,
       not a 0-token block). This happened with both full trust and TOFU-only trust.
     - The TOFU-only path (only `trusted_hash`) breaks on update too. Its `.hook-trust/<sha>`
       baseline is written the first time hooks are discovered (even by `hooks/list`) and is
       never refreshed. Recovery: write `trusted_content_hash`, or delete the baseline file so
       it re-baselines. Both gave a 0-token block again. [verified-experiment, verifier, n=1 each]
10. **0.167.2 parity holds in exec and in a daemon-attached TUI.**
    - Checked: trusted, untrusted, plugin with computed trust, the toggle sequence, keyword, and
      resume.
    - The 0.167.2 daemon resumed a 0.167.1 thread and kept running the hooks.
    - No behaviour-measurement runs were done on 0.167.2 (n=0). [verified-experiment]
    - Verifier: on 0.167.2 (dead-code task), off 0/3 spawned and on 3/3 spawned (3 agents each,
      `fork_turns="none"`). Medians were 37 s / 61k tokens vs 87 s / 361k, close to 0.167.1
      (36 s / 53k vs 86 s / 371k).
      [verified-experiment, n=3+3]
11. **Spill: a CC-sized skill needs `additionalContextLimit = 0` on the handler.**
    - At the default limit (2500 tokens), a 17.5 KB context was cut to 10,001 chars with
      "Warning: truncated output (original token count: 4425)" and "Full hook output saved to:
      /tmp/hook_outputs/…".
    - With `additionalContextLimit = 0` it arrived whole: 17,525 chars.
    - The limit is part of the trust hash. [verified-experiment + verified-source]
    - Verifier (0.167.2, 18,340 B skill): the truncated size is not a constant 10,001. The cut
      came to 10,103 chars ("original token count: 4718 … Total output lines: 144"). With limit 0
      it arrived whole at 18,869 chars. The spill copy is written to
      `std::env::temp_dir()/hook_outputs/<thread_id>/`. The file is mode 644 and the directories
      755, so the full hook output is world-readable in a shared `/tmp`, outside CODEX_HOME.
      [verified-experiment + verified-source]

---

## 2. Experiments

Common tools, all in `$P/tools/`:
- `mkhome.py <home> <repo>`: builds a scratch home as above.
- `install.py <home> [--ultra toml|json|none] [--fake-am] [--no-trust] [--ctx-limit N] [--env K=V]`:
  writes codex-ultra hooks and computed `[hooks.state]` rows.
- `hookhash.py`: computes declaration hashes.
- `plughash.py <cache_root> <plugin>@<mkt> [--emit-toml]`: computes plugin hashes.
- `devmsgs.py <rollout>`: lists the messages in a rollout.
- `analyze.py`: per-run metrics.
- `run1.sh`/`run2.sh`/`run3.sh`: measurement runners.

### E1. Safety prerequisite: the daemon socket is keyed by CODEX_HOME (n=2 homes)

- **Goal.** Show that a scratch home gets its own daemon, so we never touch the user's.
- **Source.**
  - `app_server_control_socket_path(codex_home)` = `$CODEX_HOME/app-server-control/app-server-control.sock`
    (`app-server-transport/src/transport/mod.rs:67-73`).
  - That path is a symlink to `/tmp/codex-daemon-<uid>/<sha256(rendezvous path)>`
    (`unix_socket.rs:354` `protected_socket_path`; `uds/src/daemon_directory.rs:13-18`).
  - [verified-source]
- **Experiment.** Started the TUI with `CODEX_HOME=$P/homes/h5 codex` in tmux `cxu-standing-mode-1`
  (`-x 220 -y 60`).
  ```
  $ printf '%s' "$P/homes/h5/app-server-control/app-server-control.sock" | sha256sum
  20bc30d07b1e93b0f3d03e08d450b3004cc0bdaea48139b166469e82c118b0ac
  $ ls -la $P/homes/h5/app-server-control
  app-server-control.sock -> /tmp/codex-daemon-1000/20bc30d07b1e93b0f3d03e08d450b3004cc0bdaea48139b166469e82c118b0ac
  228774 $P/homes/h5/packages/app-server-daemon/releases/0.167.1-.../bin/codex app-server --listen unix:// ... --managed-daemon
  ```
  The user's daemon (pid 46572, 0.167.2, sockets `712bbf…`/`471d08…`) was left alone.
- **Result.** A scratch home gets its own daemon, binary copy and socket.
  [verified-experiment]
- **Cleanup.** `codex app-server daemon stop` leaves a `pid-update-loop` process running, which
  was killed by pid. At the end, no `cxu-scratch-standing-mode` process, tmux session or socket
  was left.

### E2. Computed declaration hashes for config.toml / hooks.json hooks

- **Goal.** Trust hooks without bypass by writing `[hooks.state."<key>"] trusted_hash`.
- **Source.**
  - **Key.** `<absolute source file>:<event_label>:<group_index>:<handler_index>`
    (`hooks/src/lib.rs:105,125`).
  - **Hash.** `sha256:` + sha256 of compact sorted-key JSON of `{"event_name": <label>,
    "hooks": [<normalized handler>], "matcher"?: <matcher>}`
    (`hooks/src/engine/discovery.rs` hook_hash; `config/src/fingerprint.rs`).
  - **Normalization.**
    - The handler is `{type, command, timeout, async}`.
    - timeout defaults to 600, and is clamped to 1-3 for SessionEnd/Interrupt.
    - `statusMessage` is included if set.
    - `additionalContextLimit` is included only if ≠ 2500, and only for
      PreToolUse/PostToolUse/SessionStart/UserPromptSubmit/SubagentStart.
    - The matcher is included only for matcher-capable events.
  - The hash covers the **command string only, not the script it runs**. Editing
    `ultra_hook.py` needed no re-trust (observed).
  - [verified-source + verified-experiment]
- **Validation.**
  - Hashes the TUI wrote after "t trust all" matched `hookhash.py` 7/7.
  - `hookhash.py` run on the user's real `~/.codex/hooks.json` (read-only) reproduced all 6
    `trusted_hash` values in `~/.codex/config.toml`: `logs/g7-calc-user.txt` ==
    `logs/g7-user-trusted.txt`.
  - 13/13 in total. [verified-experiment]
- **exec, trusted (h2, n=1).**
  - `CODEX_HOME=$P/homes/h2 timeout 180 codex exec --json -C $P/repos/r1 "Reply with exactly: PONG"`.
  - Both SessionStart and UPS hooks logged `emit`.
  - The rollout shows the developer message from the hook.
- **exec, untrusted (h3, `--no-trust`, n=1).**
  - Same command. No hook ran: there was no hooklog or amlog file.
  - Untrusted hooks are skipped silently in exec. [verified-experiment]
  - Verifier: n=2 more (u1 on 0.167.1, u2 on 0.167.2). Neither created a hook log. The only
    error item was the unrelated "loading hooks from both" warning; there was no untrusted-hook
    warning.
- **mcp_tool numeric input (verifier).** In `hooks/list` the currentHash for a `PreToolUse`
  `mcp_tool` handler with `input {"z":1,"a":"ü"}` matched only after each number is wrapped as
  `{"$serde_json::private::Number":"1"}`. Without that wrapping it was `9c7e…` instead of
  `59be…`. The 9/9 match on both binaries also covered:
  - timeout omitted, 7, and 0→1;
  - a SessionEnd timeout of 30 clamped to 3;
  - a Unicode `statusMessage`;
  - `additionalContextLimit` values 0, 2500 (dropped) and 20000 on UPS, and 99 on Stop (dropped);
  - `async`;
  - a regex matcher, and an ignored UPS matcher.
  [verified-experiment]

### E3. Daemon-attached TUI with computed trust; toggles; compaction; daemon auto-update (h5)

- **Goal.** Show computed trust works in a TUI attached to a (scratch) daemon, plus the mode
  mechanics live.
- **Setup.**
  ```
  python3 -I tools/mkhome.py $P/homes/h5 $P/repos/r1
  python3 -I tools/install.py $P/homes/h5 --ultra toml --fake-am --skill
  echo off > $P/homes/h5/ultra-state/default
  tmux new-session -d -s cxu-standing-mode-1 -x 220 -y 60 "cd $P/repos/r1 && CODEX_HOME=$P/homes/h5 codex; sleep 600"
  ```
- **The hooks run inside the scratch daemon process.**
  - The hook logs its process ancestry: `228774:codex:$P/homes/h5/packages/app-server-daemon/releases/0.167.1-…/bin/codex
    <- 228674:codex:~/.codex/packages/standalone/releases/0.167.1-…/bin/codex <- bash`.
  - No trust dialog appeared. [verified-experiment]
- **Hook log** (event, source, prompt, injected context chars, block reason):
  ```
  0.167.1 SessionStart startup          0
  0.167.1 UserPromptSubmit 'ultra on'   2087  codex-ultra: ultra mode ON for this session
  0.167.1 UserPromptSubmit '$ultra off' 290   codex-ultra: ultra mode OFF for this session
  0.167.1 UserPromptSubmit 'ultra on'   463   codex-ultra: ultra mode ON for this session   (skill not re-sent: same window)
  0.167.1 UserPromptSubmit 'Read README.md…' 0
  0.167.1 SessionStart compact          2087  (FULL + skill re-injected after /compact)
  0.167.1 UserPromptSubmit 'Reply with exactly: AFTER-COMPACT' 0
  ...
  0.167.2 SessionStart resume           0     (daemon auto-updated to 0.167.2, thread resumed)
  0.167.2 UserPromptSubmit 'ultra status' 0   codex-ultra: ultra mode is ON (default off)
  0.167.2 UserPromptSubmit 'ultra off'  290   codex-ultra: ultra mode OFF for this session
  ```
- **The TUI rendered:**
  ```
  › ultra on
  • Blocked by hook
    └ codex-ultra: ultra mode ON for this session
    Worked for <1s • 14:31
  ```
- **Result.**
  - Computed trust works in the daemon-attached TUI.
  - The toggle turns are blocked, so they are not sent to the model.
  - Compaction re-fires `SessionStart{source:"compact"}`, which re-injects FULL plus the skill.
  - The scratch daemon later auto-updated to 0.167.2 (`releases/0.167.2-…`). It resumed the
    thread and kept running the hooks.
  - Hook config is re-read per new thread in a running daemon: a changed command took effect on
    the next TUI start without stopping the daemon.
  - [verified-experiment]
- **Verifier (t1, 0.167.2 TUI attached to its own scratch 0.167.2 daemon, socket `31ca7987…` =
  sha256 of the t1 rendezvous path).**
  - No dialog appeared, and the toggles were blocked.
  - `/compact` produced a `replacement_history` without FULL. `SessionStart{compact}` then
    re-injected 2087 chars.
  - The hook-log sizes were identical to the table above.
  - The re-read is stronger than stated: `/new` in the **same** running TUI picked up a changed
    hook command plus newly computed `[hooks.state]` rows, with no TUI or daemon restart.
  - The 0.167.1→0.167.2 daemon auto-update was not reproduced. [verified-experiment, n=1]

### E4. Coexistence with a simulated agentmemory hook (h3, h5, v2a, h8)

- **Goal.** codex-ultra runs alongside the user's agentmemory hooks without editing them.
- **Setup.**
  - `proto/fake_agentmemory.py` sits in `<home>/hooks.json` with SessionStart, UPS, Stop, and
    PreToolUse with matcher `Edit|Write|Read|Glob|Grep`. This mirrors the user's agentmemory
    layout.
  - It logs each call and adds `AGENTMEMORY-FAKE-CONTEXT (<event>)`.
- **Result, codex-ultra in `config.toml [hooks]`** (v2a on 0.167.2, h5 on 0.167.1).
  - Both hooks run.
  - The rollout has both developer contexts: FULL plus skill (2087 chars) and the AM marker.
  - Every run emits a warning: the exec error item `"loading hooks from both $P/homes/v2a/hooks.json
    and $P/homes/v2a/config.toml; prefer a single representation for this layer"`, and the TUI
    shows the same text under "Warnings · Startup".
  - Source: `hooks/src/engine/discovery.rs` load loop. [verified-experiment + verified-source]
- **Result, codex-ultra as a plugin** (h8, E9).
  - Fake-AM hooks.json is untouched: same 4 groups, mtime unchanged since creation.
  - Both contexts reach the model, with 0 `error` items in `logs/p2-trusted.jsonl`.
  - **No warning.** [verified-experiment]
- **Side finding about agentmemory.**
  - Its `PreToolUse` matcher `Read|Glob|Grep` can never match in Codex. Shell tools are named
    `Bash`, apply_patch matches `Write`/`Edit`, and spawn_agent matches `Agent`
    (`core/src/tools/hook_names.rs:37,49,55`).
  - The fake PreToolUse hook never fired across exec_command-only runs.
  - The SessionStart part also re-injects on every `exec resume`.
  - [verified-source + verified-experiment]

### E5. Mode state machine (unit) and exec toggle sequence on 0.167.2 (v2a)

- **Unit test** (`proto/tests/unit.py` piping synthetic payloads; `logs/unit.txt`).
  - Sparse reminder at prompts 11 and 22 after `ultra on`, which is CC's "since >= 10" rule.
  - FULL plus skill on compact.
  - EXIT once on `$ultra off`.
  - Keyword fires on each `ultracode` turn, with the skill once per window.
  - Children's UPS is skipped, and SubagentStart returns CHILD.
  - The memory agent is skipped.
  - `ultra default on` persists, and a new session starts with FULL plus skill.
  - Keyword matcher: 16 cases. The one mismatch (`<b>ultracode</b>`) was a wrong test
    expectation, not a matcher bug.
  - [verified-experiment, synthetic]
- **Live exec on 0.167.2.** `B2=~/.codex/packages/app-server-daemon/releases/0.167.2-…/bin/codex`.
  The default was set on.
  ```
  CODEX_HOME=$P/homes/v2a timeout 120 $B2 exec --json "ultra off" < /dev/null
  CODEX_HOME=$P/homes/v2a timeout 120 $B2 exec --json resume $TID "<prompt>" < /dev/null   # for each next prompt
  ```
  Hook log (event, source, prompt, context chars, reason):
  ```
  SessionStart startup                    2087
  UserPromptSubmit 'ultra off'            290  codex-ultra: ultra mode OFF for this session   (turn: 0 tokens)
  SessionStart resume                     0
  UserPromptSubmit 'Reply with the single word PONG.' 0
  SessionStart resume                     0
  UserPromptSubmit 'ultracode: reply with exactly PONG2' 179   (keyword, one turn)
  SubagentStart                           272  (the model spawned "verify_exact_reply" even for PONG2)
  SessionStart resume                     0
  UserPromptSubmit 'ultra on'             463  codex-ultra: ultra mode ON for this session
  ```
- **Result.**
  - The mode is per-session and survives `exec resume`.
  - A blocked prompt's context is still recorded as a developer message and costs 0 model
    tokens until the next real prompt.
  - Inefficiency: a first prompt of "ultra off" in a default-on session records FULL plus skill
    and then EXIT, about 2.4 KB wasted.
  - `exec resume` re-fires `SessionStart{resume}` on every call. The hook de-dupes via its
    `marker`, but the fake AM did not.
  - [verified-experiment]
- **Verifier.**
  - **Blocked toggle.** On both 0.167.1 (m1) and 0.167.2 (m2) it gave `usage in=0 out=0`.
  - **Next request.** The next real prompt's request (`CODEX_ROLLOUT_TRACE_ROOT` payloads)
    contained, in order:
    - base instructions, skills list, `<multi_agent_role>`;
    - Codex's 271-char `<multi_agent_mode>`;
    - env context;
    - the probe SessionStart context;
    - the probe UPS context **of the blocked turn**;
    - FULL;
    - the probe `SessionStart{resume}` context;
    - the user prompt;
    - the probe UPS context.
  - The blocked prompt text itself is not recorded. So a co-installed agentmemory-style UPS
    hook also gets its context recorded on every toggle turn.
  - **Guardian thread.** exec traces also show a separate "guardian" thread
    (`session_source: {subagent: {other: "guardian"}}`, `gpt-5.6-luna`, read-only, approval
    never). No hook fired for it (n=1).
  - **Sparse reminder, live** (sp3, `CODEX_ULTRA_SPARSE_N=2`, exec plus 7 `exec resume`).
    `$ultra on` was blocked with FULL. SPARSE was emitted on resumed prompts 3 and 6, and the
    rollout has the SPARSE developer message right after user prompts 3 and 6. So the period is
    N+1, which matches 11/22 at N=10.
  - **Measurement pitfall.** `turn.completed.usage` after `exec resume` is the thread's
    running total, not the turn's. Seven 1-word replies reported `input_tokens`
    8962, 17943, 26975, … 63357. [verified-experiment, n=1 session]

### E6. Toggle UX in the TUI (h5)

- **`[tui.presets]`.** Config:
  ```toml
  [tui.presets."1"]
  input = "ultra on"
  label = "Ultra mode ON"
  [tui.presets."2"]
  input = "ultra off"
  label = "Ultra mode OFF"
  [tui.keymap.chat]
  open_presets = "alt-u"
  ```
  - Both `/presets` and `alt-u` show `Presets  1 · Ultra mode ON  2 · Ultra mode OFF`.
  - Pressing `1` submits at once, and the hook logs `UserPromptSubmit 'ultra on' … block`.
  - That makes a two-keystroke toggle. [verified-experiment]
- **`$ultra` skill mention.**
  - The `$` popup lists the skill. From the plugin it shows as "ultra (codex-ultra) [Skill]".
  - Typing `$ultra off` reaches UPS as the literal prompt `'$ultra off'`, and the hook blocks
    it. [verified-experiment]
  - Verifier (0.167.2 TUI): choosing the popup entry with Tab gives `'$ultra  off'` (two
    spaces), which is still blocked. The blocked turn's rollout has no skill-body injection.
    [verified-experiment]
- **Keyword `ultracode`.** It affects one turn only (E5). [verified-experiment]
- **Profile.**
  - Legacy `[profiles.ultra]` is rejected by `-p`; `$CODEX_HOME/ultra.config.toml` works.
    Verifier: the rejection is a hard error, not a fallback. "--profile `ultra` cannot be used
    while …/config.toml contains legacy `profile = "ultra"` or `[profiles.ultra]` config; move
    those settings into …/ultra.config.toml". The v2 file is a second user layer, and
    `model_reasoning_effort = "ultra"` from it was applied. [verified-experiment]
  - `codex -p ultra` shows "Running without the shared background server: --profile requires
    embedded mode." (`tui/src/startup_orchestration.rs:669`).
  - The hooks still run, but in the TUI process: its ancestry is only the standalone `codex`.
  - So a profile-based mode costs the daemon attachment. [verified-experiment + verified-source]

### E7. SubagentStart payload and child isolation

- **Source** (`core/src/hook_runtime.rs:138-160`).
  - Only `SubAgentSource::ThreadSpawn` children with session-start source Startup or Fork
    dispatch `SubagentStart`.
  - Other sub-agent sources get no start hook.
  - Children never get SessionStart.
  - UPS never fires for inter-agent input (round 1, F1).
  - [verified-source]
- **Payload** (from `homes/h7b/hooklog.jsonl`).
  - `session_id` = the **root's** session id (`01a1d293-83b7…`, same as the root's SessionStart).
  - `agent_id` = the child thread id.
  - `agent_type` = `"default"`.
  - `transcript_path` = the child's own rollout.
  - Per-session state therefore naturally covers the whole tree. [verified-experiment]
- **Forked children.**
  - A `fork_turns="all"` child rollout replays the parent history, including the parent's FULL
    developer message.
  - Then come the developer message "You are now a newly spawned child agent…"
    (`core/src/agent/history.rs:437`), `<multi_agent_role>` (2453 chars), and **Codex's own
    `<multi_agent_mode>`**:
    - at default effort, the 271-char "Any earlier instruction enabling proactive multi-agent
      delegation no longer applies. Do not spawn sub-agents unless…";
    - under ultra effort, the 520-char "Proactive multi-agent delegation is active … (no matter
      if you are root or subagent)".
    - Source: `prompts/src/model_messages/multi_agent.rs:46-47`.
  - The prototype's FULL uses the same `<multi_agent_mode>` tag, so Codex's later message
    supersedes it. [verified-experiment + verified-source]

### E8. Behaviour measurement: mode on/off x effort high/ultra (n=5 per cell) and child probes

- **Task.** Repo `$P/repos/r2` has 5 modules (textutil, stats, cache, dates, kvconf) with 10
  planted bugs:
  - textutil:6, textutil:11;
  - stats:11, stats:17;
  - cache:12, cache:19;
  - dates:5, dates:22;
  - kvconf:9, kvconf:17.
- **Prompt (fixed).** "Review every Python module in this repository for correctness bugs. For
  each bug give file:line, a one-line explanation and a fix. Do not modify any files."
- **Command** (`tools/run1.sh <cond> <i>`, 3 in parallel):
  ```
  cd $P/repos/r2; CODEX_HOME=$P/homes/h7<cond> timeout 900 codex exec --json -s read-only [-c model_reasoning_effort=ultra] "$PROMPT" < /dev/null
  ```
- **Homes** (all have the codex-ultra hooks with computed trust):

  | Home | Mode | Effort | Other |
  |---|---|---|---|
  | h7a | off (default off) | high (user default) | |
  | h7b | on (default on) | high | |
  | h7c | off | ultra | |
  | h7d | on | ultra | |
  | h7f | on | high | `run2.sh` prompt asks for exactly one `fork_turns="all"` sub-agent "reviewer"; CHILD hook present |
  | h7g | on | high | as h7f, but the SubagentStart hook removed |
  | h7h | on | ultra | `run3.sh`, run1 prompt, SubagentStart hook removed |

- **Metrics** (`tools/analyze.py`).
  - Root `spawn_agent` calls.
  - Descendants via `session_meta.parent_thread_id`, and their own spawn calls (counted only
    after the fork marker).
  - Whether children carry CHILD/FULL text.
  - Cumulative `total_token_usage.total_tokens` from the last `token_count` of each rollout,
    summed over root and children: a cost proxy that includes cached input.
  - Recall: planted `file:line` (±1) in the final message.

- **Results** (`logs/analyze-final.txt`). The verifier and critic columns count runs with a
  spawned task named `*verif*`/`*audit*` or `*critic*`.

  | cond | n | root spawns per run | verifier | critic | grandchild spawns | median s (range) | median tokens root / children / total | recall/10 |
  |---|---|---|---|---|---|---|---|---|
  | a off, high | 5 | 0,0,0,0,0 | 0/5 | 0/5 | - | 49 (43-65) | 42k / 0 / 42k | 10,10,10,10,10 |
  | b on, high | 5 | 5,5,5,5,5 | 5/5 | 5/5 | 0 | 130 (117-136) | 169k / 232k / 397k | 10,10,10,10,10 |
  | c off, ultra | 5 | 2,3,3,3,3 | 0/5 | 0/5 | 0 | 84 (57-100) | 101k / 70k / 173k | 10,10,10,10,10 |
  | d on, ultra | 5 | 5,5,5,5,5 | 5/5 | 5/5 | 0 | 168 (158-184) | 163k / 230k / 386k | 10,10,10,10,10 |
  | f fork-all, CHILD | 3 | 1,1,1 | - | - | 0 | 106 (102-111) | 68k / 89k / 153k | 9,10,10 |
  | g fork-all, no CHILD | 3 | 1,1,1 | - | - | 0 | 108 (98-119) | 68k / 92k / 143k | 10,10,10 |
  | h on, ultra, no CHILD | 3 | 3,5,4 | 2/3 | 1/3 | 0 | 180 (161-193) | 171k / 233k / 403k | 10,10,9 |

  - **Spawn patterns.**
    - b and d always used `fork_turns="none"`, for example `review_text_dates`, `review_stats`,
      `review_cache`, `verify_findings`, `completeness_critic`. This is the skill's patterns
      1-4.
    - c omitted `fork_turns` every time (default full fork), for example `review_dates_stats`,
      `review_cache_kv`. It never used a verifier or critic.
  - **Children's context.**
    - All 25+25+14 children in b/d/c carried CHILD. 0 carried FULL, because they used fork
      none, or c's mode was off.
    - In f/g, 3/3 forked children carried the inherited FULL (desc_has_FULL=1). f's also had
      CHILD; g's did not.
    - Grandchild spawns were 0 everywhere, including g and h with no CHILD.
  - **Briefs are opaque.**
    - `spawn_agent.message` and children's `send_message` payloads appear in rollouts only as
      `pv_eyJ…` protected values on this provider.
    - So it is not possible to check whether the root wrote "do not spawn further agents" into
      briefs. A phrase scan of the briefs found none, which only means they are unreadable.

- **Result.**
  - Mode-on changes behaviour deterministically at n=5. Exact two-sided p for complete
    separation, 5 vs 5, is 2/252 ≈ 0.008, for both a-vs-b spawns and c-vs-d verify/critic.
  - It costs ~2.7x wall time and ~9.5x tokens on this small task.
  - No recall difference is measurable (ceiling).
  - Ultra effort alone produces cheaper, unstructured fan-out.
  - [verified-experiment]
- **Verifier replication on a different task.**
  - **Repo.** `$V/repos/r2`, with `$V=/tmp/cxu-scratch-verify-standing-mode`. It is a different
    repo from `$P/repos/r2`, with `shop/{util,billing,inventory,api,reports}`, `main.py` and
    tests.
    - 7 dead functions: `slugify_legacy`, `legacy_total`, `Invoice.void`, `restock_all`,
      `_rebuild_index`, `handle_debug`, `to_html`.
    - Traps reachable only via dict dispatch or tests: `handle_ping`, `to_csv`, `truncate`,
      `normalize_ws`.
    - `round_half_even_old` is called only by dead code.
  - **Prompt.** "Find every function or method … defined but never called or referenced …
    List each as path:function_name … Do not modify any files."
  - **Command.** `timeout 900 codex exec --json -s read-only` (`$V/tools/brun.sh`, metrics from
    `$V/tools/vanalyze.py`).

  | cond | binary | n | root spawns | names (examples) | median s (range) | median tokens | recall/7 |
  |---|---|---|---|---|---|---|---|
  | A off, high | 0.167.1 | 5 | 0,0,0,0,0 | - | 36 (35-39) | 53k | 7 x5 |
  | B on, high | 0.167.1 | 5 | 3,4,3,3,3 | `inventory_audit`+`billing_reports_audit`+`api_tests_audit` (no verifier/critic); `reference_audit`+`semantic_verifier`+`completeness_critic`; `…`+`verify_and_critic` | 86 (72-87) | 371k | 7 x5 |
  | C off, ultra effort | 0.167.1 | 5 | 1,1,1,1,2 | `independent_audit` x3, `unused_audit`, two module audits | 58 (53-61) | 149k | 7 x5 |
  | E off, high | 0.167.2 | 3 | 0,0,0 | - | 37 (37-39) | 61k | 7 x3 |
  | D on, high | 0.167.2 | 3 | 3,3,3 | `…`+`completeness_critic`; `…`+`independent_reference_check`+`completeness_critic`; `…`+`independent_verifier` | 87 (84-97) | 361k | 7 x3 |

  - **Fan-out.** The on/off separation replicated: 0/8 vs 8/8, all `fork_turns="none"`.
  - **Structure.** The 5-agent skeleton did not: 3-4 agents per run. One run (B1) had only
    module reviewers, and the full "3 reviewers plus verifier plus critic" pattern appeared
    0/8. A critic or completeness agent appeared 6/8 (B 4/5, D 2/3), and none under C.
  - **Cost.** 2.4x time and 7.0x tokens on 0.167.1; 2.4x and 5.9x on 0.167.2.
  - **Recall.** At ceiling everywhere again.
  - **Children.** 31 children, 0 grandchild spawns. [verified-experiment]

### E9. Plugin packaging: skill + hooks + MCP via a local marketplace (h8 on 0.167.1, v2p on 0.167.2)

- **Layout**
  - `$P/mkt/.agents/plugins/marketplace.json`:
    `{"name":"cxu-standing","plugins":[{"name":"codex-ultra","source":{"source":"local","path":"./plugins/codex-ultra"},"category":"Productivity"}]}`
  - `$P/mkt/plugins/codex-ultra/` contains:
    - `.codex-plugin/plugin.json`;
    - `hooks/hooks.json`, with 3 events each running `python3 -I "$PLUGIN_ROOT/ultra_hook.py"`,
      timeout 10;
    - `ultra_hook.py`;
    - `skills/ultra/SKILL.md`;
    - `.mcp.json` `{"mcpServers":{"ultra":{"command":"python3","args":["-I","./ultra_mcp.py"],"cwd":"."}}}`;
    - `ultra_mcp.py`, a minimal stdio MCP with tool `ultra_status`.
- **Install** (h8 = fake-AM only, then the plugin):
  ```
  CODEX_HOME=$P/homes/h8 timeout 30 codex plugin marketplace add $P/mkt     -> Added marketplace `cxu-standing`
  CODEX_HOME=$P/homes/h8 timeout 30 codex plugin add codex-ultra@cxu-standing
  ```
  - This created `plugins/cache/cxu-standing/codex-ultra/0.0.1/`.
  - It wrote `[marketplaces.cxu-standing]` and `[plugins."codex-ultra@cxu-standing"] enabled = true`.
- **Untrusted.**
  - `codex exec` (`logs/p1-untrusted.jsonl`): the plugin hooks were silently skipped, with no
    warning item. Fake AM ran.
  - TUI (`cxu-standing-mode-8`) showed a dialog: "Hooks need review / 3 hooks are new or changed.
    / Hooks can run outside the sandbox after you trust them."
  - The detail view showed:
    - `Source Plugin - codex-ultra@cxu-standing`;
    - `Command python3 -I "$PLUGIN_ROOT/ultra_hook.py"`;
    - `Trust New hook - review required`.
  - `t` trusts one hook; the overview offers "t trust all". [verified-experiment]
  - Verifier (own marketplace `cxu-verify`, home p1):
    - Untrusted exec skip and no warning: confirmed.
    - **The plugin skill is loaded even while its hooks are untrusted.** exec `ultra on` made the
      model reply "Ultra mode is on. I'll use parallel agents and independent verification…"
      (18,221 input tokens). No hook ran and no state was written.
    - So an untrusted or broken install *looks* like it works. [verified-experiment, n=1]
- **What the TUI writes** (`logs/p-computed.toml` is the plughash output; values identical):
  ```toml
  [hooks.state."codex-ultra@cxu-standing:hooks/hooks.json:session_start:0:0"]
  trusted_hash = "sha256:440bc254…"            # declaration hash, same algorithm as E2
  trusted_content_hash = "sha256:73ff3d18…"    # bundle content hash
  ```
  - Source:
    - The app-server splits the opaque `decl/content` approval value from `hooks/list` into
      the two keys (`app-server/src/config_manager_service.rs:434-462`).
    - The content hash is sha256 seeded with `codex-plugin-bundle-v1`. It runs over a sorted
      DFS of the plugin cache dir, encoding each entry as u64-LE name length, name, and then
      `directory`, or `file` plus u64-LE size and data. `__pycache__`, `.venv`, `*.pyc` and
      `*.egg-info` are skipped (`hooks/src/engine/plugin_fingerprint.rs:15-41`).
    - `verify()` re-hashes before **every** hook run (`hooks/src/engine/plugin_trust.rs:28-48`).
    - If `trusted_content_hash` is absent, a TOFU baseline in `$CODEX_HOME/.hook-trust/` is
      used (round 1, 04).
  - `plughash.py` matched 3/3. [verified-source + verified-experiment]
  - Verifier: an independent implementation (`$V/tools/vtrust.py plugin`) matched
    `hooks/list` currentHash `decl/content` 3/3 on 0.0.1 and 3/3 on 0.0.2.
  - TOFU detail (p2, only `trusted_hash` written): the `.hook-trust/<sha>` baseline was created
    by the first discovery, which was a `hooks/list` call, before any run. After the 0.0.2
    update it still held the 0.0.1 value (`4e66…`). TOFU is therefore pinned to the first-seen
    content, and an update breaks it exactly like full trust. [verified-experiment]
- **Running in the TUI** (trusted, h8 daemon).
  - Hook ancestry is `…/homes/h8/packages/app-server-daemon/releases/0.167.1-…/bin/codex`.
  - `ultra on` gave "Blocked by hook / codex-ultra: ultra mode ON for this session".
  - The MCP tool `ultra.ultra_status` returned `env_has_PLUGIN_DATA: false`.
  - Source: for `.codex-plugin` plugins, `.mcp.json` relative `cwd` is joined to the plugin
    root, but no PLUGIN_DATA env is injected (`codex-mcp/src/plugin_config.rs`).
  - The hooks do get PLUGIN_ROOT/PLUGIN_DATA (plus CLAUDE_* aliases) (`hooks/src/engine/discovery.rs:314-319`).
  - PLUGIN_DATA is `$CODEX_HOME/plugins/data/codex-ultra-cxu-standing`, outside the hashed
    cache root, so state writes do not break trust. [verified-experiment + verified-source]
- **Update to 0.0.2.** The version was bumped and a skill line appended, then `codex plugin add
  codex-ultra@cxu-standing` was run again.
  - The cache dir `0.0.1/` was deleted and `0.0.2/` created.
  - Declaration hashes are unchanged. The content hash changed to `sha256:c2b82a73…8512`.
  - In the **already-running TUI**, the next prompt showed "• Hook failed └ plugin contents
    changed; hook approval required". The prompt still went to the model, so the mode is
    silently off.
  - On **TUI restart**, the review dialog listed the hooks as "· modified / Trust Modified since
    last trusted - review required", with no diff shown.
  - After replacing `trusted_content_hash` with the `plughash.py` value, there was no dialog and
    the hook ran ("ultra mode is OFF (default off)").
  - exec with the trusted 0.0.2 plugin plus fake AM gave 0 error items and both contexts present
    (FULL plus skill, 2125 chars). [verified-experiment]
  - Verifier (p1 full trust and p2 TOFU, 0.167.1, n=1 each).
    - **Running TUI.** "• Hook failed └ plugin contents changed; hook approval required" was
      reproduced. The following unblocked `ultra off` reached the model, which read
      `ultra_hook.py` and wrote the PLUGIN_DATA state file to `off` itself.
    - **TUI restart.** It gave "Hooks need review / 3 hooks are new or changed…" with
      "[!] … · modified / Trust Modified since last trusted - review required" and no diff.
    - **exec after the update.** The hooks were skipped silently in both p1 and p2. The model
      answered `ultra status` itself ("Ultra mode is **OFF** for this session…") at 65,824 and
      57,083 input tokens.
    - **Recovery.** For p1, re-writing `trusted_content_hash`; for p2, deleting the
      `.hook-trust/<sha>` file. Each restored a 0-token block (`usage in=0 out=0`).
    - **Cleanup.** The `pid-update-loop` survived `daemon stop` again and was killed by pid.
    - [verified-experiment]
- **0.167.2** (v2p).
  - The plugin was installed with `$B2 plugin marketplace add` / `$B2 plugin add`, and
    `plughash.py --emit-toml >> config.toml` was run.
  - `$B2 exec` ran the plugin hooks with no bypass and no dialog (FULL plus skill, 2125 chars).
    [verified-experiment]
- **No CLI trust command.** `codex --help` (0.167.1) lists no `hooks` subcommand. Headless trust
  means writing `[hooks.state]` (computed) or calling the app-server config API.
  [verified-experiment]

### E10. Memory-consolidation agent filter (h4, n=1)

- **Command.**
  `CODEX_HOME=$P/homes/h4 timeout 240 codex exec --json -c features.memories=true "Reply with the single word PONG."`
- **Hook log.** Both events showed the memory agent's signature (cwd basename, null
  transcript_path) and were skipped:
  - `SessionStart startup cwd=$P/homes/h4/memories_v2 tp=None action=skip-memory-agent`;
  - `UserPromptSubmit … "Consolidate the supplied rollout summaries into memory_summ…" action=skip-memory-agent`.
- **Result.** The filter works. The user's real home likely has memories on, so codex-ultra
  needs this filter in production. [verified-experiment]
- **Verifier (n=3 more).**
  - **Homes.** mm, mm2 and mm3 were built with `vhome.py --memories`, each starting from a copy
    of a home with 5 prior rollouts. mm and mm2 ran 0.167.1; mm3 ran 0.167.2.
  - **Runs.** Each ran one exec `Reply with the single word PING.`. The hook log showed both
    events from `cwd=…/memories_v2 tp_null=True action=skip-memory-agent`, and
    `Consolidate the supplied rollout summari…` for UPS, in 3/3 homes.
  - **Repeat runs.** Two more execs in mm started no consolidation agent, so it runs only when
    there are un-consolidated rollouts. [verified-experiment]

### E11. Spill limit (s1 default, s2 `additionalContextLimit = 0`; n=1 each)

- **Setup.**
  - `install.py <home> --ultra toml [--ctx-limit 0] --env CODEX_ULTRA_SKILL_FILE=/tmp/cxu-scratch-ultracode/authoring-ref.txt`
    uses the ~17 KB CC authoring reference as the "skill".
  - Default set on.
  - Run: `codex exec --json "Reply with the single word PONG."`.
- **s1 (default limit 2500 tokens).** In the s1 rollout (`homes/s1/sessions/2026/11/13/rollout-…-01a1d29e-….jsonl`), the developer message was cut to 10,001 chars: head plus
  tail, "Warning: truncated output (original token count: 4425)\nTotal output lines: 138", and
  "Full hook output saved to: /tmp/hook_outputs/01a1d29e-…/d23618c8-….txt".
- **s2.** `config.toml` contains `additionalContextLimit = 0` on the SessionStart and UPS
  handlers (2 matches). The rollout shows `developer 17525 '<multi_agent_mode>Ultra mode is on…'`,
  untruncated, and the turn used `input_tokens: 12670`.
- **Source.**
  - `hooks/src/output_spill.rs:16` (`AdditionalContextLimit`) and `:126-127`.
  - `0` disables spilling. Non-default values enter the trust hash (E2).
  - [verified-experiment + verified-source]
- **Verifier (sp1/sp2, 0.167.2, 18,340 B / 140-line skill file).**
  - **Default limit.** The context came to 10,103 chars, starting with "Warning: truncated output
    (original token count: 4718)\nTotal output lines: 144" and ending with "Full hook output
    saved to: /tmp/hook_outputs/…". The truncated length therefore varies with the input; it is
    not a fixed 10,001.
  - **Limit 0.** The context arrived whole at 18,869 chars.
  - **Spill files.** `hooks/src/output_spill.rs` uses `DEFAULT_HOOK_OUTPUT_TOKEN_LIMIT = 2_500`
    and `std::env::temp_dir()` + `hook_outputs/<thread_id>/` with `fs::create_dir_all`. The
    file was `-rw-r--r--` and the directories `drwxr-xr-x`, so other local users can read hook
    output. Spill files outlive the process: the original investigator's 14:56 dirs
    (`01a1d29e-…`) were still in `/tmp/hook_outputs` at 15:53. [verified-experiment + verified-source]

---

## 3. Prototype

The prototype lives under `/tmp/cxu-scratch-standing-mode/`, not in the repo.

- **`proto/ultra_hook.py`.** One stdlib-only script serves SessionStart, UserPromptSubmit and
  SubagentStart.
  - **Configuration** via env:
    - `CODEX_ULTRA_STATE`, else `PLUGIN_DATA`, else `./state`;
    - `CODEX_ULTRA_LOG`, else `$PLUGIN_DATA/hooklog.jsonl`;
    - `CODEX_ULTRA_SPARSE_N` (10);
    - `CODEX_ULTRA_SKILL_FILE`.
  - **State.**
    - `<state>/sessions/<session_id>.json` holds `{on, marker, since, window, skill_window}`.
    - `<state>/default` holds `on|off`.
  - **Texts.**
    - FULL, SPARSE and EXIT are wrapped in `<multi_agent_mode>`, so they interact with Codex's
      own mode messages.
    - KEYWORD and CHILD are plain.
    - The skill body is wrapped in `<ultra_orchestration_reference>`.
  - **Rules.**
    - Enter (SessionStart startup/clear/fork/compact, or `ultra on`, or the first prompt after
      the default turned on) sends FULL, plus the skill once per window. Compaction increments
      the window.
    - `resume` with history intact sends nothing.
    - UPS on a child (`agent_id` set) is skipped.
    - The toggle regex `^\s*\$?ultra\s+(on|off|status|default on|default off)\s*[.!]?\s*$`
      blocks with a reason.
    - SPARSE is sent once `since >= SPARSE_N`. `since` is reset to 0 on enter and on SPARSE,
      so the period is `SPARSE_N + 1` prompts (live, N=2: prompts 3 and 6; verifier).
    - EXIT is sent once after off.
    - The `ultracode` keyword uses CC's quote/path-aware matcher (`protected_spans`,
      `has_keyword`) and adds KEYWORD plus the skill if not yet sent in this window.
    - SubagentStart always adds CHILD.
    - The memory agent is skipped.
- **`proto/skills/ultra/SKILL.md`.** The orchestration reference:
  - fan out;
  - self-contained briefs with `fork_turns="none"` and "do not spawn further agents";
  - verify then synthesise;
  - completeness critic;
  - no silent caps;
  - anti-patterns.
- **`mkt/`.** The same hook, skill and MCP packaged as plugin `codex-ultra@cxu-standing`.
- **Tools.**
  - `tools/hookhash.py` and `tools/plughash.py` compute offline trust hashes.
  - `tools/install.py` is the scratch installer that writes computed trust.
  - `proto/fake_agentmemory.py` is the coexistence stand-in.
  - `tools/analyze.py` and `tools/run{1,2,3}.sh` are the measurement scripts.
- **Run it** (scratch only):
  ```
  P=/tmp/cxu-scratch-standing-mode
  python3 -I $P/tools/mkhome.py $P/homes/X $P/repos/r1
  # config-layer variant:
  python3 -I $P/tools/install.py $P/homes/X --ultra toml [--fake-am] [--skill] [--ctx-limit 0]
  # or the plugin variant:
  CODEX_HOME=$P/homes/X codex plugin marketplace add $P/mkt
  CODEX_HOME=$P/homes/X codex plugin add codex-ultra@cxu-standing
  python3 -I $P/tools/plughash.py $P/homes/X/plugins/cache/cxu-standing/codex-ultra/<ver> codex-ultra@cxu-standing --emit-toml >> $P/homes/X/config.toml
  cd $P/repos/r1 && CODEX_HOME=$P/homes/X codex        # then type: ultra on | ultra off | ultra status | ultra default on
  ```
- **What it proves.**
  - CC's ultracode cadence (full plus skill, sparse, exit, keyword) can be reproduced in Codex
    with trusted hooks, without bypass, in TUI plus daemon and in exec, on 0.167.1 and 0.167.2.
  - It coexists with agentmemory.
  - It measurably changes orchestration behaviour.

---

## 4. Implications for the architecture choice

- **The standing-mode trigger should be a plugin.** The bundle is hooks.json plus the skill,
  plus an optional MCP. It is installed from a codex-ultra local marketplace, and its installer
  writes computed `[hooks.state]` rows (declaration plus content hash) into the user's config.
  - This avoids the "loading hooks from both" warning next to agentmemory, never touches
    agentmemory's files, ships the skill in the `$` popup, and keeps state in PLUGIN_DATA
    outside the hashed root.
  - The cost is strict content trust. The installer must re-write `trusted_content_hash` after
    **every** plugin update. Otherwise the mode silently turns off: fail-open in a running TUI,
    silent skip in exec.
  - Verifier: "silently off" understates it. The skill stays loaded, so the model sees the
    toggle text and **role-plays the mode**. It gave a fake "Ultra mode is on" with an untrusted
    plugin, edited PLUGIN_DATA state itself after an update, and answered `ultra status` at
    57-66k tokens. The self-check below is therefore mandatory, and the skill text should say
    that only a hook block reason confirms a toggle. [verified-experiment, n=1 each]
  - A post-update self-check is needed. An exec probe can confirm the `ultra status` block
    reason; the installer can also read `hooks/list` via app-server.
  - Alternative: `[hooks]` tables in config.toml. Trust is simpler, since the hash covers the
    command only and script edits need no re-trust. That is weaker security, and it triggers
    the warning beside agentmemory's hooks.json.
  - [verified-experiment + inferred]
- **Toggle design.**
  - Typed `ultra on/off/status` and the `$ultra on` mention are blocked by UPS: 0 model
    tokens, context recorded.
  - Presets `alt-u` then `1/2` cover the TUI. `ultra default on|off` sets new sessions.
  - `ultracode` gives a one-turn opt-in.
  - Avoid profiles and `-p`, which lose the daemon. Avoid `developer_instructions`, which leak
    to children (round 1).
  - The same grammar works for exec drivers: `exec "ultra on"`, then `exec resume`.
  - [verified-experiment]
- **Mode vs effort.**
  - Treat `model_reasoning_effort="ultra"` as an independent knob. It adds unstructured fan-out
    on its own.
  - The mode (FULL plus skill) is what yields the verify/critic structure. Combining the two
    added latency (168 vs 130 s) with no structural or recall gain on this task.
  - [verified-experiment]
  - Verifier: on a second task, ultra effort alone again spawned no critic (0/5), but 3/5 runs
    spawned an "independent_audit" cross-check. "Only the mode adds verification" is
    task-dependent. The combined condition was not re-run.
- **This mode is still model-driven orchestration.** It reliably makes the model orchestrate:
  5/5 runs, same skeleton on the original task. The verifier's dead-code task gave 8/8 fan-out
  but a varying 3-4-agent skeleton, with the full reviewer-verifier-critic pattern in 0/8. So
  the *fact* of orchestration is reliable, but its *shape* is not. It gives no barrier, schema
  or journal, and no quality gain was demonstrated.
  - For deterministic workflows, the hybrid in round-1 08 §5(e) stands: hooks plus the skill
    are the trigger and "how to orchestrate" layer inside the TUI.
  - The runtime is a code-mode JS cell (in-session), or an MCP/app-server driver or external
    `codex exec` workers for heavy or unattended jobs.
  - The skill can point the model at that runtime. The SessionStart/UPS cadence keeps the
    instruction alive across compaction and long sessions.
  - [inferred from E8 plus round 1]
- **Children.**
  - Codex's own per-child `<multi_agent_mode>` message supersedes an inherited FULL, so the
    root-only reminder does not leak behaviourally. In 82 children there were 0 grandchildren,
    with or without CHILD (verifier: 31 more, also 0).
  - Keep CHILD via SubagentStart as cheap insurance, and use the root `session_id` it carries to
    share per-tree state.
  - [verified-experiment, n limited]
- **Size.** If codex-ultra ships a CC-sized (~17 KB) skill through hooks, set
  `additionalContextLimit = 0` on its handlers, and include it in the computed hash. Otherwise
  the head/tail is truncated. Or rely on Codex's skill loader, and keep the hook text short
  (FULL plus pointer). [verified-experiment]
- **Production hygiene.**
  - Filter the memory agent.
  - De-dupe `SessionStart{resume}`.
  - Skip child UPS.
  - Avoid emitting FULL and then EXIT on a first-prompt toggle.
  - Note: agentmemory's own `Read|Glob|Grep` matcher never fires in Codex. That is a user-side
    gap, not codex-ultra's. Verifier, from source: `Edit|Write|Read|Glob|Grep` contains only
    `[A-Za-z0-9_|]`, so `hooks/src/engine/matcher.rs` treats it as an exact pipe list. Only
    `Edit`/`Write` can match, via the `apply_patch` aliases.
  - Verifier: the spill copy in world-readable `/tmp/hook_outputs` is another reason to keep hook
    output under the limit, or to set the limit to 0.

---

## 5. Remaining open questions

1. **Quality benefit.** On this 10-bug task, recall was at ceiling in every condition. A harder
   benchmark with off-recall < 100%, or with false positives scored, is needed to show whether
   ~9.5x tokens buy anything. (Verifier: a second, 7-item dead-code task was also at ceiling,
   21/21 runs at 7/7. Still open.)
2. **Sparse reminder live.** The cadence (prompts 11, 22) is verified only with synthetic
   payloads. It was not run live over 11+ real TUI turns. Neither was its effect on behaviour
   late in a long session. (Verifier: partly answered. Live in exec with `SPARSE_N=2` over 7
   resumed prompts, SPARSE was emitted and recorded at prompts 3 and 6. A TUI run at N=10 and
   the behavioural effect are still open.)
3. **Brief auditing.** Spawn briefs and child results are opaque `pv_…` values in rollouts on
   Bedrock. We cannot verify whether the root followed "self-contained brief / do not spawn".
   Check whether this differs on the OpenAI direct provider (G8).
4. **Grandchild risk under ultra effort without mode or CHILD.** Not measured here; h had the
   mode on. Children get "no matter if you are root or subagent". n=3 (12 children) is small,
   and no stress test with broader tasks or nested decomposition was done.
5. **Plugin update UX.**
   - There is no `codex hooks` CLI. The trust dialog shows no diff.
   - A running TUI fails open. exec skips silently.
   - Is there a supported headless re-trust path (app-server `hooks/list` plus config write
     with the opaque `decl/content` value)? It is source-read only, not exercised here.
6. **MCP has no session identity.** Plugin MCP servers get no PLUGIN_DATA and no session id. A
   `ultra_status`/`ultra_toggle` MCP tool cannot know which session it serves without the
   model passing it.
7. **Real-home install.** By rule, nothing was written to `~/.codex`. The installer semantics
   for the user's real config were only reproduced on a copy. It must be confirmed that writing
   `[hooks.state]` and `[plugins.*]` into the real config (with the daemon running) is picked up
   without a daemon restart. Per-thread re-read was observed in scratch.
8. **0.167.2 behaviour runs.** Mechanics parity was verified, but there were no on/off
   measurement runs on 0.167.2 (n=0). (Verifier: answered. On 0.167.2, off 0/3 vs on 3/3
   spawned, with the same costs as 0.167.1.)
9. **First-prompt toggle waste.** FULL plus skill followed by EXIT is ~2.4 KB. Deferring
   SessionStart injection to the first UPS would fix it, at the cost of the mode not being in
   context before the first prompt. Not tested.
10. **`/tmp/hook_outputs` spill files** are written outside CODEX_HOME. Their permissions and
    retention were not checked. (Verifier: answered. Files are 644 and dirs 755 under
    `temp_dir()/hook_outputs/<thread_id>/`, and they persist after exit. Treat them as a
    local information leak.)

---

## Verification (adversarial pass)

### Method

- **Who and when.** An independent verifier, 2026-11-13. Everything was re-run live in
  `$V=/tmp/cxu-scratch-verify-standing-mode/`, using the verifier's own tools, hooks, repos and
  marketplace. None of `$P`'s scripts were executed.
- **Scratch homes.** Built with `$V/tools/vhome.py`: a copy of `~/.codex/config.toml` with
  `[mcp_servers.*]`/`[hooks.*]` stripped, `memories=false` unless stated, and the repo trusted.
- **Hooks.** Installed with `$V/tools/vinstall.py`, with trust rows computed by
  `$V/tools/vtrust.py`, which is an independent hash implementation.
- **Agentmemory stand-in.** `$V/hooks/probe.py` in `hooks.json`.
- **Binaries.** `codex` is 0.167.1. `B2` is the managed 0.167.2. Bedrock `gpt-6.1-sol`.
- **Trust bypass.** Never used.
- **Overall verdict.** The mechanics held up fully, and several are stronger than stated. The
  behavioural specifics (fixed skeleton, cost ratios, "ultra effort has no verifier")
  over-generalized from one task. The plugin failure mode is worse than "silently off".

### Claims checked

1. **E1: daemon socket keyed by CODEX_HOME. CONFIRMED** (n=2 more homes).
   - `readlink $V/homes/t1/app-server-control/app-server-control.sock` gives
     `/tmp/codex-daemon-1000/31ca7987d171…`, which equals `sha256` of the rendezvous path. p1
     gave `5e527384…`.
   - Hook ancestry in t1 was the t1 daemon pid 436566 (0.167.2).
   - At the end, `/tmp/codex-daemon-1000` held only the user's `471d08…` and `712bbf…`.
2. **E2/TL;DR 1: declaration hash. CONFIRMED, with a missing fact.**
   - `vtrust.py decl $V/homes/hash1/hooks.json …` was compared with `hooks/list` currentHash from
     a stdio `app-server` on each binary, scratch home only. The result was 9/9 on both
     binaries, over the odd variants listed under E2.
   - The user's real `~/.codex/hooks.json` (read-only) gave 6/6 against the `trusted_hash`
     values in `~/.codex/config.toml`.
   - The missing fact is the `mcp_tool` numeric `input` quirk. Before the fix, the mcp_tool row
     was `9c7e…` vs the real `59be…`. `$P/tools/hookhash.py` line 43 has the same gap.
3. **E9: plugin decl plus content hash. CONFIRMED** (3/3 on 0.0.1 and 3/3 on 0.0.2, against
   `hooks/list` `decl/content`).
4. **E2: untrusted hooks skipped silently in exec. CONFIRMED** (n=2: u1 0.167.1, u2 0.167.2).
   - `exec --json "Reply with exactly: PONG"` gave PONG at 8693 input tokens.
   - No `ultra.log`/`probe.log` was created, and there was no untrusted-hook warning.
   - The untrusted plugin was silent too, but see claim 16.
5. **E2: hash covers the command, not the script. CONFIRMED** (m3). Editing the hook script
   from emitting MARK-A to MARK-B changed the injected context on the next run, with no
   re-trust.
6. **TL;DR 3/E5: blocked toggle costs 0 tokens, context still recorded. CONFIRMED** on both
   binaries (m1 0.167.1, m2 0.167.2).
   - The toggle turn gave `usage in=0 out=0`. The next prompt was PONG at 9209 input tokens.
   - Missing facts, now added to E5: the request order (Codex's 271-char `<multi_agent_mode>`
     before FULL), that a co-installed UPS hook's context is recorded on the blocked turn, the
     guardian thread, and the cumulative `usage` pitfall after `exec resume`.
7. **TL;DR 2/E4: coexistence warning in the config layer; none as a plugin. CONFIRMED.**
   - exec: the error item "loading hooks from both …/hooks.json and …/config.toml" appeared in
     m1, m2, u1 and u2.
   - TUI (t1): "Warnings · 1 of 1 · Startup".
   - Plugin (p1): `hooks/list` warnings `[]` and 0 error items.
8. **TL;DR 5/E8: mode-on gives 5 sub-agents every time, 3 reviewers plus verifier plus critic,
   2.7x/9.5x. CORRECTED** (n=5+5 on 0.167.1, 3+3 on 0.167.2, different task).
   - Command: `$V/tools/brun.sh <cond> <bin> <n>` (the dead-code prompt; `exec --json -s
     read-only`, timeout 900).
   - Fan-out replicated: 0/8 vs 8/8, `fork_turns="none"` 8/8, p ≈ 0.00016.
   - The skeleton did not replicate: 3,4,3,3,3 and 3,3,3 agents, and the full pattern 0/8.
   - Cost was 2.4x time and 5.9-7.0x tokens. Recall was at ceiling (7/7, 21/21 runs).
   - The TL;DR and §4 were reworded to say the fact of fan-out is reliable but its shape and
     cost are task-dependent.
9. **TL;DR 6: ultra effort alone gives no verifier or critic. PARTLY CORRECTED** (n=5).
   - 1,1,1,1,2 agents, `fork_turns` omitted 5/5, 58 s, 149k tokens.
   - 3/5 runs spawned an `independent_audit` cross-check, which the report's own `*audit*` name
     metric counts as a verifier.
   - Critic 0/5, so that part holds.
   - The d condition (ultra plus mode) was not re-run.
10. **TL;DR 7/E7: no grandchildren; SubagentStart carries the root session_id; no child UPS.
    CONFIRMED** (31 more children). The result was 0 grandchild spawns (counted only after the
    fork marker), root `session_id` in 31/31 SubagentStart events, and 0 child UPS. The
    "overrides" wording is now marked as inferred from message order.
11. **E3: computed trust in a daemon-attached TUI; toggles; compaction. CONFIRMED** (t1, 0.167.2
    TUI plus its own 0.167.2 daemon, tmux `cxu-verify-standing-mode-1`).
    - No dialog appeared, and `ultra on`/`$ultra off`/`ultra status` were blocked.
    - Presets: `alt-u` then `1` submitted at once and was blocked.
    - `/compact`: `replacement_history` had no FULL, then `SessionStart{compact}` gave 2087.
    - The hook-log sizes were identical to E3.
12. **E3: config re-read per new thread. CONFIRMED, and stronger.** `/new` in the same running
    TUI picked up a changed command and new `[hooks.state]` rows.
13. **TL;DR 4/E6: `-p` detaches from the daemon; legacy profile rejected. CONFIRMED, with more
    precision.**
    - TUI `-p ultra` printed "Running without the shared background server: --profile requires
      embedded mode.", and the hook ancestry was then the TUI process.
    - A legacy `[profiles.ultra]` causes the hard error quoted in E6.
    - The v2 `ultra.config.toml` applied `model_reasoning_effort="ultra"`.
14. **E6: `$ultra` mention blocked. CONFIRMED, with additions.** The popup Tab gives
    `'$ultra  off'` (two spaces), which is still blocked. The blocked turn got no skill body.
15. **TL;DR 8/E10: memory agent filtered. CONFIRMED** (n=3 more: mm and mm2 on 0.167.1, mm3 on
    0.167.2).
    - Each ran `exec --json -s read-only "Reply with the single word PING."` in a
      `--memories` home with 5 prior rollouts.
    - Each logged `SessionStart startup memories_v2 tp_null=True skip-memory-agent` and
      `UserPromptSubmit … "Consolidate the supplied rollout summari…" skip-memory-agent`.
    - Further execs in mm started no consolidation agent.
16. **TL;DR 9/E9: plugin update makes the mode silently turn off. CORRECTED (understated).**
    The TUI "Hook failed … plugin contents changed", the restart "modified" dialog with no
    diff, and the silent exec skip all reproduced (p1). In addition:
    - the untrusted plugin's skill made the model fake "Ultra mode is on" (18k tokens);
    - the model wrote PLUGIN_DATA state itself after an unblocked `ultra off`;
    - exec `ultra status` was answered by the model at 57-66k tokens;
    - TOFU-only trust (p2) breaks the same way, because the `.hook-trust` baseline is pinned at
      first discovery (even `hooks/list`);
    - recovery works by re-writing `trusted_content_hash`, or by deleting the baseline file
      (each gave `usage in=0 out=0`).
17. **TL;DR 11/E11: spill cuts to 10,001 chars; limit 0 keeps it whole. CORRECTED (number) and
    CONFIRMED (mechanism)** (sp1/sp2 on 0.167.2, `--env
    CODEX_ULTRA_SKILL_FILE=$V/hooks/bigskill.txt`).
    - The cut came to 10,103 chars ("original token count: 4718", "Total output lines: 144").
    - With limit 0 the context was whole at 18,869 chars.
    - Open question 10 is answered: the spill file is 644, the dirs are 755 under
      `/tmp/hook_outputs/<thread_id>/`, and they persist after exit.
18. **TL;DR 3/E5: sparse reminder. CONFIRMED live, wording made precise** (sp3, 0.167.1, n=1
    session).
    - Commands: `exec --json -s read-only '$ultra on'`, then 7 × `exec resume --json -c
      sandbox_mode='"read-only"' <tid> "Reply with only the number i."`. `exec resume` rejects
      `-s`.
    - With `CODEX_ULTRA_SPARSE_N=2`, SPARSE was emitted at prompts 3 and 6 and recorded as
      developer messages after those prompts. The period is N+1.
19. **E4: agentmemory's `Read|Glob|Grep` never matches. CONFIRMED (source).**
    `hooks/src/engine/matcher.rs` makes an all-`[A-Za-z0-9_|]` pattern an exact pipe list.
    `core/src/tools/hook_names.rs` exposes only `Bash`, `apply_patch` (aliases `Write`/`Edit`),
    `spawn_agent` (`Agent`), `write_stdin` and `mcp__…`.
20. **TL;DR 10/§5.8: no 0.167.2 behaviour runs. SUPERSEDED.** The verifier ran n=3+3 on 0.167.2
    (claim 8), with the same separation and similar costs.

### Unverifiable or not re-tested

- **Daemon auto-update.** The 0.167.1→0.167.2 daemon auto-update with thread resume (E3) was
  not reproduced. The verifier's scratch daemon started at 0.167.2.
- **Plugin MCP environment.** The claim that plugin MCP servers get no `PLUGIN_DATA` was not
  re-tested (the verifier's plugin had no MCP server).
- **Quality benefit.** Both tasks were at ceiling.
- **The d and h conditions** (ultra effort plus mode) and the f/g fork-all probes were not
  re-run.
- **Sparse reminder in the TUI** at N=10 over 11+ turns, and its behavioural effect late in a
  session.
- **Real-home install** and brief auditing (§5.3 and §5.7), which are out of scope by the
  safety rules.

### Cleanup

- **Daemons.** Both scratch daemons the verifier started were stopped with `codex app-server
  daemon stop`: t1 (pid 436566) and p1. Their surviving `pid-update-loop` processes (436686 and
  469739) were killed by pid.
- **tmux.** Sessions `cxu-verify-standing-mode-1`…`-4` were killed.
- **Shared tmux server.** The tmux server process (pid 436116) still shows the verifier's
  first `new-session` command line, but it now hosts another investigator's session
  `cxu-vtui-a`. It was left running.
- **User's daemon.** The user's daemon (pid 46572) and its sockets were never touched.
