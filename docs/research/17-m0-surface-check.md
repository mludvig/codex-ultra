# 17 - M0: surface check and scratch harness

Implementation round, 2026-11-14. This covers milestone M0 of `docs/PLAN.md`.

## What was built

| File | Purpose |
|---|---|
| `tools/scratch.py` | Scratch CODEX_HOME builder (the plan's `mkhome.py`): user config minus `[mcp_servers]`/`[hooks]`, `memories = false`, the ADR 0002 managed block, optional mock provider, catalog, hooks and trust rows. Includes the socket-hash guards and `dump_catalog()`. |
| `tools/hookhash.py` | Report-12 trust-hash calculator, copied in as the canonical implementation. |
| `tools/mock_responses.py` | Loopback Responses-API SSE mock that plays the model from a script. |
| `tools/surface_check.py` | The ADR 0015 contract probe: 19 checks per binary (317 LOC, against a ≤300 budget). |
| `test/harness/appserver.py` | Stdio JSON-RPC driver for `codex app-server`: initialize, thread/turn start, steer, interrupt, notification waits filtered by `threadId`. It declines server requests. |
| `test/harness/smoke_appserver.py` | Driver smoke test: a plain turn, a steer during a cell, an interrupt during a cell. |

Usage:
- `python3 -I tools/surface_check.py --bin PATH [--bin PATH ...]` exits 0 only if every check passes on every binary.
- `python3 -I test/harness/smoke_appserver.py --bin PATH [...]` runs the driver smoke test.

**Method.**
- The mock plays the model, so the probes test mechanics only: tools, hook payloads and channels, rollouts and the sandbox. They make no claims about model behaviour (ADR 0017).
- Every home is under `/tmp/cxu-scratch-{surface,smoke,m0}/` and passes `assert_scratch_home`. No daemon socket was opened; the stdio app-server is a child process.
- The user's `~/.codex/config.toml` was only read.
- One run takes about 3 s per binary.

## Results

Binaries:
- 0.167.1: `~/.local/bin/codex`
- 0.167.2 and 0.168.0: `~/.codex/packages/app-server-daemon/releases/<v>-x86_64-unknown-linux-musl/bin/codex`

| Check | What it pins | Relied on by | 0.167.1 | 0.167.2 | 0.168.0 |
|---|---|---|---|---|---|
| `code_mode_exec_tool` | `exec` is a custom tool whose description says "Defaults to 1800000 ms" | ADR 0002 | 5/5 | 5/5 | 5/5 |
| `collaboration_namespace` | top-level `collaboration` namespace with spawn/list/followup/send/interrupt | ADR 0002 | 5/5 | 5/5 | 5/5 |
| `feature_stages` | `code_mode`, `multi_agent_v2`, `hooks` and `plugins` effective `true` and not `removed` | ADR 0015 | 1/1 | 1/1 | 1/1 |
| `cell_timers` | `setTimeout` works (200 ms sleep took 200-202 ms); `performance` is `undefined` | ADR 0010 | 5/5 | 5/5 | 5/5 |
| `cell_collab_tools` | `tools.collaboration__*` callable in the root cell | ADR 0001 | 5/5 | 5/5 | 5/5 |
| `pretool_bash_payload` | a cell-nested shell reaches PreToolUse as `Bash` with only `{command}` and no `agent_id` | ADR 0007 | 5/5 | 5/5 | 5/5 |
| `codex_thread_id` | `$CODEX_THREAD_ID` in a root-cell shell equals the root `session_id` | PLAN §3.1 | 5/5 | 5/5 | 5/5 |
| `pretool_root_spawn` | matcher `collaborationspawn_agent` fires once for the root with `{task_name, message, fork_turns}` | ADR 0007 | 5/5 | 5/5 | 5/5 |
| `list_agents_shape` | `{agents:[{agent_name:"/root/<task>", agent_status:{completed:"…"}}]}` | runtime poller | 5/5 | 5/5 | 5/5 |
| `subagent_start` | one SubagentStart with `agent_id`; the child rollout `agent_path` is `/root/<task>` | ADR 0006 | 5/5 | 5/5 | 5/5 |
| `subagent_stop_fields` | `agent_id`, `agent_type` (`default`), `agent_transcript_path` (exists), `last_assistant_message`, `stop_hook_active` | ADR 0008 | 5/5 | 5/5 | 5/5 |
| `hook_context_channels` | SessionStart and UPS context reach the root request; SubagentStart context reaches the child | ADR 0006 | 5/5 | 5/5 | 5/5 |
| `no_root_text_in_child` | no root-only context in any child request; no root-only hook events for the child | ADR 0006 | 5/5 | 5/5 | 5/5 |
| `lever_b_child_spawn` | a child spawn reaches PreToolUse with `agent_id`; a deny stops it; 0 grandchild requests | ADR 0007 | 5/5 | 5/5 | 5/5 |
| `command_execution_record` | a cell-nested child command appears in the child rollout with `command=["/bin/bash","-c",cmd]`, `aggregated_output` and `exit_code` | ADR 0008 | 5/5 | 5/5 | 5/5 |
| `child_tmp_0700` | a child can create a 0700 dir under `/tmp` | ADR 0011 | 5/5 | 5/5 | 5/5 |
| `followup_task` | `followup_task` restarts a completed child; the new text shows in `list_agents` | ADR 0005 | 5/5 | 5/5 | 5/5 |
| `stop_block_once` | Stop `block` feeds the reason back; the second Stop has `stop_hook_active: true` | ADR 0012 | 5/5 | 5/5 | 5/5 |
| `untrusted_hooks_inert` | the same hooks without trust rows run 0 times (negative control) | ADR 0015 | 5/5 | 5/5 | 5/5 |

- `feature_stages` was added after the five repeats and ran once per binary.
- The final run's JSON is in `experiments/m0-surface-check/results.json`.
- Driver smoke test, n=1 per binary on all three: the plain turn completed; the steer text reached the next model request (`SAW-STEER`); `turn/interrupt` ended the 60 s cell turn as `interrupted` with no visible delay; the app-server exited 0.

## Findings

1. **A mock provider needs the provider's catalog** [verified-experiment, ADR 0017].
   - Cause: with the custom `cxumock` provider, `codex debug models` lists the 12-entry OpenAI catalog. `global.openai.gpt-6.1-sol` is not in it.
   - Effect: the root still got V2, because the managed `enabled = true` forces it. Children got **no** collaboration tools (`tools.collaboration__spawn_agent is not a function`). Lever B was never exercised, and that check failed on 0.167.1 and 0.168.0 alike.
   - Fix: the user-provider catalog (`v2`, `tool_mode` unset) loaded through `model_catalog_json`. With it, the child spawn reached PreToolUse with `agent_id` 5/5.
   - Production consequence: under the real catalog children *can* spawn, so lever B is load-bearing in production, not redundant.
2. **The OpenAI catalog's `gpt-6.1-sol` entry is a different surface** [verified-experiment].
   - It is `code_mode_only`. Requests carry no top-level `tools`; the tools arrive in an `additional_tools` input item (`functions`: exec/wait/request_user_input; `clock`: sleep).
   - Probes that use that slug do not represent the user's Bedrock surface.
3. **A lever B deny reaches the child cell as a thrown error** [verified-experiment, 15/15]. The text is `Tool call blocked by PreToolUse hook: <reason>. Tool: collaborationspawn_agent`, so the M2 deny reason is read by the child model and should say what to do instead.
4. **SubagentStop fires once per child turn** [verified-experiment, 15/15].
   - The initial turn and the follow-up turn each fired one SubagentStop, each with its own `turn_id`, its own `last_assistant_message` and `stop_hook_active: false`. SubagentStart fired once per child.
   - The M4 audit must key on `(agent_id, turn_id)`, and must expect a repaired lane to be audited again.
5. **Stop re-entry keeps the turn id** [verified-experiment, 15/15]. Both Stop events carried the same `turn_id`; the second had `stop_hook_active: true`. That supports the guard's once-per-epoch rule (ADR 0012).
6. **The feature stages are unchanged in substance** [verified-experiment].
   - 0.168.0 marks `multi_agent` (V1) `deprecated`, as in report 15.
   - `plugin_hooks` is `removed` on all three versions. It is a removed compatibility flag; plugin hooks are ordinary hooks (report 04 §2).
   - `code_mode` and `instant_interrupt` are still `under development`.

## Not covered here (owed elsewhere)

- TUI against a scratch managed daemon, n≥5: M6.
- Plugin content-hash trust on 0.168.0 and a 0-token `ultra status`: M2. ADR 0015 lists both as surface checks; add them when they exist.
- `aggregated_output` truncation in the audit: M4.
- Every model-behaviour claim: live tests in PLAN §8.
- Whether a steer makes a blocked cell yield early: not measured by the smoke test. See report 16 E3.
