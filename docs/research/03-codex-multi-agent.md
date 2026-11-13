# 03 - Codex native sub-agent / multi-agent machinery (codex-cli 0.167.1)

Scope: what OpenAI Codex CLI ships natively for spawning and coordinating sub-agents, and how far that gets codex-ultra towards Claude Code's deterministic "dynamic workflows" + "ultracode" runtime. The two earlier reports in this directory cover the CC side (01, 02).

The following were researched:

- Features: `multi_agent`, `multi_agent_v2`, `multi_agent_v2_dynamic_tools`, `agent_message_board`, `runtime_agent_instances`, `wake_on_agent_messages`, `subagent_default_context_limits`, `subagent_thread_environments`.
- Source areas, all under `/tmp/cxu-src/codex/codex-rs`: `core/src/agent/*`, `core/src/tools/handlers/multi_agents*`, `core/src/session/*`, `prompts/src/model_messages/multi_agent.rs`, `features/src/*`, `message-board*`, `runtime-agent-instance`, `hooks/src/schema.rs`.

Claim tags:

- `[verified-experiment]`: confirmed by a live run. The command and output are given.
- `[verified-source]`: read in source at the cited file:line. Used where a live run was not feasible or not needed.
- `[inferred]`: a reasoned conclusion that was not directly observed.

## Experiment environment

- Binary: `codex --version` -> `codex-cli 0.167.1` [verified-experiment].
- Provider and model: provider id `amazon-bedrock-runtime`, root model `global.openai.gpt-6.1-sol`, effort `high` (all from the user's config). Seen in trace payload `2.json`: `{'model': 'global.openai.gpt-6.1-sol', 'model_provider_id': 'amazon-bedrock-runtime'}` [verified-experiment].
- Scratch CODEX_HOME: `/tmp/cxu-scratch-multiagent/codexhome`. It holds a copy of `~/.codex/config.toml` with the `[mcp_servers.*]` and `[hooks.*]` tables removed and no `hooks.json`. The hook experiment used a second home, `/tmp/cxu-scratch-multiagent/codexhome-hooks`, containing only a hook I wrote. Scratch roles live in `codexhome/agents/{reviewer,writer}.toml` and `/tmp/cxu-scratch-multiagent/roles/critic.toml`.
- Common command form (cwd `/tmp/cxu-scratch-multiagent/work`):

  ```
  CODEX_HOME=/tmp/cxu-scratch-multiagent/codexhome \
  CODEX_ROLLOUT_TRACE_ROOT=/tmp/cxu-scratch-multiagent/traceNN \
  timeout 400 codex exec --skip-git-repo-check --disable memories --json [FLAGS] "<PROMPT>" \
    < /dev/null > expNN.jsonl 2> expNN.err
  ```

  `CODEX_ROLLOUT_TRACE_ROOT` writes every raw request/response payload, children included, into one bundle per root. All wire-level claims below come from those payloads. `< /dev/null` is required: without it `codex exec` blocks on "Reading additional input from stdin..." until the timeout (the first exp08 attempt ended rc=124) [verified-experiment].
- Adversarial re-runs (runs v01-v16, see the Verification section at the end) used a fresh scratch tree, `/tmp/cxu-scratch-ma-verify/{codexhome,codexhome-hooks,work}`. Its config is lines 1-46 of `~/.codex/config.toml` with `memories = false`, no `[mcp_servers.*]`/`[hooks.*]`, and the `work` dir marked trusted. The command form is the same.

## 1. TL;DR

- **Two separate tool surfaces.**
  - V1 is namespace `multi_agent_v1`: `spawn_agent`, `send_input`, `wait_agent`, `close_agent`, `resume_agent`. It addresses agents by id. `wait_agent` returns the child's final text.
  - V2 is namespace `collaboration`, renameable: `spawn_agent`, `send_message`, `followup_task`, `wait_agent`, `interrupt_agent`, `list_agents`. It addresses agents by task path (`/root/a/b`). `wait_agent` returns no content. The child's final answer arrives as a separate `agent_message` input item: `Message Type: FINAL_ANSWER ... Payload:\n<text>`.
  - The model catalog chooses the surface per model (gpt-6.1-sol -> V2). `features.multi_agent_v2=true` forces V2. `-c model_catalog_json=<edited catalog>` forces V1.
  - Seen from a driver: in the `codex exec --json` event stream, V1 child prompts and final messages appear in `collab_tool_call` events (`spawn_agent` `prompt`, and `wait`/`close_agent` `agents_states` `{status, message}`). V2 emits only `collab_tool_call` `wait` events with `agents_states: {}`, so a V2 child's output is never in the stream [verified-experiment v03, v08, v12].
  - [verified-experiment exp04, exp06, exp19, v01, v03; verified-source config/mod.rs:1687-1714]
- **Cross-model task delivery fails in V2 on this provider.** The V2 `message` fields are `"encrypted": true`. The model emits an opaque `pv_...` token, and only a child on the same model as the author can read it. Every child on a different model reported an empty task, e.g. gpt-6-luna: "I received an empty task payload".
  - Unaffected: same-model children with a different reasoning effort, V1 (plaintext), and board posts.
  - [verified-experiment exp09, exp10, exp17, exp25, exp19]
- **Concurrency and depth limits.**
  - V2: `features.multi_agent_v2.max_concurrent_threads_per_session` (default 4, which counts the root, so 3 children). Spawning beyond it fails with `collab spawn failed: agent thread limit reached`. Idle finished children are evicted first to make room. V2 has no depth limit.
  - V1: `agents.max_threads` (default 6) and `agents.max_depth` (default 1, so children cannot spawn). `max_threads` is a serde alias of `agents.max_concurrent_threads_per_session` (config_toml.rs:772-774). `max_depth` is documented "Ignored by V2".
  - [verified-experiment exp07, exp08, exp19, exp22, v04, v12; verified-source residency.rs:187-300, config/mod.rs:259-270]
- **Roles exist but cannot widen permissions.**
  - Ways to define a role: `$CODEX_HOME/agents/*.toml`, a trusted project's `.codex/agents/*.toml` (each config layer's `<config_folder>/agents/` is scanned recursively, agent-roles/src/loader.rs:75-78; live in v05), or `-c agents.<name>.description=... -c agents.<name>.config_file=...`.
  - What a role can set: model, effort, developer_instructions (plus verbosity, personality and service tier). It can also switch tools off.
  - What it cannot set: `sandbox_mode` and `approval_policy` in a role file are ignored. The child keeps the parent's sandbox.
  - Built-in roles: `default`, `explorer`, `worker`.
  - [verified-experiment exp09, exp11; verified-source agent/role.rs:69-126, 345-405]
- **No native structured output for children.** `codex exec --output-schema` applies to the root request only. However, a `SubagentStop` hook that returns `{"decision":"block","reason":...}` re-prompts the child until its final message validates. Only the gated answer reaches the parent. Codex does not bound the retries, so the hook must [verified-experiment exp20, exp21, v08, v13; verified-source turn.rs:752-788].
- **Delegation can be made aggressive with config alone.**
  - `model_reasoning_effort=ultra` swaps the default "do not spawn unless asked" mode text for "Proactive multi-agent delegation is active...". The root then fanned out unprompted (exp13, reproduced in v07). On the wire, `ultra` becomes the catalog's `multi_agent_reasoning_effort` (`xhigh` for sol), else `max` (protocol/src/openai_models/reasoning_effort.rs:10-40).
  - `features.multi_agent_v2.multi_agent_mode_hint_text`, `root_agent_usage_hint_text` and `subagent_usage_hint_text` replace those developer messages verbatim. The hint "always delegate" made the root spawn a child even for "Reply with OK only" (exp14).
  - [verified-experiment exp12, exp13, exp14]
- **The message board is a shared SQLite discussion board for one agent tree.** It holds channels, threads, posts and subscriptions. It requires `--enable multi_agent_v2 --enable agent_message_board` plus a non-default tool namespace, because the provider rejects `collaboration.create_channel` as a reserved namespace. Posts are plaintext and readable across models [verified-experiment exp16, exp18].
- **Lifecycle and isolation.**
  - `codex exec` exits as soon as the root's turn ends. Children that are still running are interrupted at shutdown and never finish: their trace shows `{"type":"turn_aborted","reason":"interrupted"}`, and the file the child was told to write never appeared (exp23, v11; exp24 and v16 with `wake_on_agent_messages`).
  - All agents share one cwd and one sandbox. Isolation exists only per process, via `codex exec --worktree`.
  - [verified-experiment exp23, exp24; verified-source exec/src/lib.rs]
- **Nothing native provides deterministic orchestration.** There is no workflow runtime, wait-all barrier, journal/resume, per-agent schema, or run-level caps. The CC equivalents are `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS`, `journal.jsonl` and `resumeFromRunId`. Native V2 is model-driven orchestration inside one session. codex-ultra therefore needs an external deterministic driver [verified-source plus inferred design conclusion].

## 2. Detailed findings

### 2.1 Which surface you get (V1 vs V2 vs disabled)

`core/src/config/mod.rs:1687-1714` [verified-source]:

```rust
pub(crate) fn multi_agent_version_override(&self) -> Option<MultiAgentVersion> {
    if self.features.enabled(Feature::MultiAgentV2) { Some(MultiAgentVersion::V2) }
    else if !self.agents_enabled { Some(MultiAgentVersion::Disabled) }
    else { None }
}
...
pub(crate) fn multi_agent_version_for_model(&self, model_multi_agent_version: Option<MultiAgentVersion>) -> MultiAgentVersion {
    self.multi_agent_version_override()
        .or(model_multi_agent_version)
        .unwrap_or_else(|| self.multi_agent_version_from_features())   // Collab feature -> V1
}
```

The precedence is:

1. `features.multi_agent_v2=true` gives V2.
2. Otherwise `agents.enabled=false` gives Disabled.
3. Otherwise the model catalog's `multi_agent_version` decides.
4. Otherwise the `multi_agent` feature (Feature::Collab, stage Stable, default true; features/src/lib.rs:1595-1599) gives V1.

`multi_agent_v2` is Stable and default false (features/src/lib.rs:1601-1605) [verified-source].

Live results:

- exp04: default `gpt-6.1-sol` gets namespace `collaboration` (V2) with no flags [verified-experiment].
- exp05: `-m global.openai.gpt-5.6-luna` gets V1 [verified-experiment].
- exp19: `-c 'model_catalog_json="/tmp/cxu-scratch-multiagent/catalog-v1.json"'` (catalog copy with `multi_agent_version:"v1"` for gpt-6.1-sol and gpt-6-luna) gives namespace `multi_agent_v1` on gpt-6.1-sol [verified-experiment].

### 2.2 V1 tool surface (namespace `multi_agent_v1`)

This is the wire capture from exp19 (trace15, payload 4.json). The namespace description is "Tools for spawning and managing sub-agents." [verified-experiment].

| tool | required | properties | verbatim description |
|---|---|---|---|
| `spawn_agent` | none | `message` (string, "Initial plain-text task for the new agent. Use either message or items."), `items` (array of {type, text, image_url, path, name, audio_url}), `agent_type`, `fork_context` (bool, "True forks the current thread history into the new agent; false or omitted starts with only the initial prompt."), `model`, `reasoning_effort` | "Spawn a sub-agent for a well-scoped task. Returns the spawned agent id plus the user-facing nickname when available. Spawned agents inherit your current model by default. ..." followed by the long delegation guidance in 2.4 |
| `send_input` | `target` | `target`, `message`, `items`, `interrupt` (bool, "True interrupts the current task and handles this message immediately; false or omitted queues it.") | "Send a message to an existing agent. Use interrupt=true to redirect work immediately. You should reuse the agent by send_input if you believe your assigned task is highly dependent on the context of a previous task." |
| `wait_agent` | `targets` | `targets` (array, "Agent ids to wait on. Pass multiple ids to wait for whichever finishes first."), `timeout_ms` ("Defaults to 30000, min 10000, max 3600000. Prefer longer waits (minutes) to avoid busy polling.") | "Wait for agents to reach a final status. Completed statuses may include the agent's final message. Returns empty status when timed out. Once the agent reaches a final status, a notification message will be received containing the same completed status." |
| `close_agent` | `target` | `target` | "Close an agent and any open descendants when they are no longer needed, and return the target agent's previous status before shutdown was requested. Completed agents remain open and count toward the concurrency limit until closed. Don't keep agents open for too long if they are not needed anymore." |
| `resume_agent` | `id` | `id` | "Resume a previously closed agent by id so it can receive send_input and wait_agent calls." |

`agent_type` is exposed only when user-defined roles are configured: `expose_agent_type: !turn_context.config.agent_roles.is_empty()` (`core/src/tools/spec_plan.rs:1494,1586`), and `config.agent_roles` holds only loaded user/project roles, not the built-ins. With no user roles, v01 had no `agent_type` param even though the built-ins exist [verified-source + verified-experiment v01 vs v05]. The V1 tools are registered as `ToolExposure::Deferred` when the model supports the tool-search tool [verified-source spec_plan.rs]. When user roles exist, the `agent_type` description reads "Agent type override for the new agent. Omit to inherit the parent agent type with a full-history fork; otherwise, `default` is used.\nAvailable roles:\n..." and then lists each role with its description. For a role that pins a model it adds "- This role's model is set to `global.openai.gpt-6-luna` and its reasoning effort is set to `low`. These settings cannot be changed." [verified-experiment exp19 wire capture]. Source: `multi_agents_spec.rs:166-200` (send_input), `:265-299` (resume/wait), `:336-358` (close), `:610-647` (properties) [verified-source].

### 2.3 V2 tool surface (namespace `collaboration` by default)

This is the wire capture from exp04 (`/tmp/cxu-scratch-multiagent/exp04-collaboration-namespace.json`) [verified-experiment].

| tool | required | properties | verbatim description |
|---|---|---|---|
| `spawn_agent` | `task_name`, `message` | `task_name` ("Task name for the new agent. Use lowercase letters, digits, and underscores."), `message` (string, **`"encrypted": true`**, "Initial plain-text task for the new agent."), `fork_turns` ("Parent history to inherit. Defaults to `all`; use `none` to start without parent history. Only `all` and `none` are supported."), `agent_type` (only when user-defined roles are configured; "Agent type override for the new agent. Omit unless explicitly asked. The selected role applies regardless of how much parent history is inherited."), `model`, `reasoning_effort` | It starts with the available-models list, then: "Spawns an agent to work on the specified task. If your current task is `/root/task1` and you spawn_agent with task_name \"task_3\" the agent will have canonical task name `/root/task1/task_3`. ... The spawned agent will have the same tools as you and the ability to spawn its own subagents.\n\nIt will be able to send you and other running agents messages, and its final answer will be provided to you when it finishes. ... Note that passing `fork_turns=\"none\"` will not pass any surrounding context to the spawned subagent, which may cause the agent to lack the context it needs to complete its task, whereas `fork_turns=\"all\"` will provide the subagent with all surrounding context." |
| `send_message` | `target`, `message` | `target` ("Relative or canonical task name to message (from spawn_agent)."), `message` (encrypted) | "Send a message to an existing agent. The message will be delivered promptly. Does not trigger a new turn." |
| `followup_task` | `target`, `message` | `target` ("Agent id or canonical task name ..."), `message` (encrypted) | "Send a follow-up task to an existing non-root target agent and trigger a turn if it is idle. If the target is already running, deliver the task promptly at message boundaries while sampling, or after the pending tool call completes." |
| `wait_agent` | none | `timeout_ms` ("Defaults to 30000, min 10000, max 3600000.") | "Wait for a mailbox update from any live agent, including queued messages and final-status notifications. The wait also ends early when new user input is steered into the active turn. Does not return the content; returns either a summary of which agents have updates (if any), an interruption summary for steered input, or a timeout summary if no activity arrives before the deadline." |
| `interrupt_agent` | `target` | `target` | "Interrupt an agent's current turn, if any, and return its previous status. The agent remains available for messages and follow-up tasks." |
| `list_agents` | none | `path_prefix` ("Task-path prefix filter without a trailing slash. Omit to list all live agents.") | "List live agents in the current root thread tree. Optionally filter by task-path prefix." |

The encrypted flag comes from `.with_encrypted()` at `multi_agents_spec.rs:217`, `:250` and `:656` [verified-source]. V2 has no `close_agent`/`resume_agent`. Agents persist until evicted under slot pressure (2.7).

V2 spawn argument validation (`core/src/tools/handlers/multi_agents_v2/spawn.rs`, `core/src/thread_spawn.rs`) [verified-source]:

- `SpawnAgentArgs` is `deny_unknown_fields`.
- `fork_context` is rejected with "fork_context is not supported in MultiAgentV2; use fork_turns instead".
- `fork_turns` accepts `none`, `all`, and legacy positive integers (treated as full history). Any other value fails with "fork_turns must be `none` or `all`".
- An empty message fails with "Empty message can't be sent to an agent".
- `hide_spawn_agent_metadata` controls whether the spawn output includes the nickname. V2 spawn returned `{"task_name":"/root/greeter"}` in v08.

In V1, a full-history fork combined with `agent_type` fails with "Full-history forked agents inherit the parent agent type; omit agent_type, or spawn without a full-history fork." V2 applies the role even on a full fork (`core/src/agent/child_config.rs`) [verified-source].

Full tool list of a V2 child: `exec_command`, `write_stdin`, `request_user_input`, `clock.*`, `apply_patch`, `view_image`, `collaboration.*`, `get_goal`/`create_goal`/`update_goal`. The root additionally has `request_user_input_async` [verified-experiment trace dumps; re-confirmed v15 payloads 4.json vs 13.json].

The `spawn_agent` description's models list ("Available model overrides (optional; inherited parent model is preferred):") is capped at `MAX_SPAWN_AGENT_MODEL_OVERRIDES = 5` picker-visible models (`core/src/agent/child_config.rs:22`) [verified-source; 5 models seen in v01].

V2 config knobs come from `MultiAgentV2ConfigToml`, `features/src/feature_configs.rs:303-361` [verified-source]. All are under `features.multi_agent_v2.*`:

- `enabled`, `max_concurrent_threads_per_session`.
- Wait timeouts: `min_wait_timeout_ms`, `max_wait_timeout_ms`, `default_wait_timeout_ms`.
- `usage_hint_enabled` is deprecated and ignored.
- Hint texts: `usage_hint_text`, `root_agent_usage_hint_text`, `subagent_usage_hint_text`, `multi_agent_mode_hint_text`.
- `subagent_developer_instructions` ("Overrides inherited developer instructions for subagents without role-specific instructions").
- `preserve_fork_prefix`.
- `tool_namespace` (regex `^[a-zA-Z0-9_-]+$`, 1-64 chars).
- `hide_spawn_agent_metadata` (default true).
- `expose_spawn_agent_model_overrides` (default true; `config/mod.rs:1426-1427`).
- `wait_agent_enabled`.
- `disable_native_tools` ("Hide native multi-agent tools while retaining the V2 runtime for host-provided tools").
- `disable_direct_message`.
- Message board: `message_board_in_memory`, `message_board_remote`.
- `non_code_mode_only`.

Related `[agents]` keys (`AgentsToml`, `config/src/config_toml.rs:766`) [verified-source]:

- `enabled`.
- `max_concurrent_threads_per_session`, alias `max_threads`.
- `max_depth` ("Maximum nesting depth for V1 agent threads. Ignored by V2.").
- `default_subagent_model` and `default_subagent_reasoning_effort`, applied when a spawn call gives none.
- `interrupt_message`.
- `job_max_runtime_seconds` ("Removed agent-job setting retained as a no-op").
- Flattened role tables (`description`, `config_file`, `nickname_candidates`).

The features `enable_fanout` (SpawnCsv) and `multi_agent_mode` are stage Removed. `defer_mailbox_preemption` and `model_catalog_in_context` are UnderDevelopment (`features/src/lib.rs:1594-1659`) [verified-source].

Live confirmation of several knobs [verified-experiment]:

- **exp14** used these settings:

  ```
  -c 'features.multi_agent_v2.tool_namespace="ultra"' \
  -c 'features.multi_agent_v2.wait_agent_enabled=false' \
  -c 'features.multi_agent_v2.disable_direct_message=true' \
  -c 'features.multi_agent_v2.multi_agent_mode_hint_text="CUSTOM-MODE-HINT: always delegate."' \
  -c 'features.multi_agent_v2.root_agent_usage_hint_text="CUSTOM-ROOT-HINT"' \
  -c 'features.multi_agent_v2.subagent_usage_hint_text="CUSTOM-SUB-HINT"' \
  -c 'features.multi_agent_v2.max_concurrent_threads_per_session=9' \
  "Reply with OK only."
  ```

  Results:
  - Wire tools were `ultra.interrupt_agent ['target']`, `ultra.list_agents ['path_prefix']`, and `ultra.spawn_agent [...]`. There was no wait, send_message or followup_task.
  - Root developer messages were `'CUSTOM-ROOT-HINT'` and `'<multi_agent_mode>CUSTOM-MODE-HINT: always delegate.</multi_agent_mode>'`. The child got `'CUSTOM-SUB-HINT'` and the same mode message.
- **exp26** used `-c 'features.multi_agent_v2.expose_spawn_agent_model_overrides=false'`. Resulting tools: `collaboration.spawn_agent ['agent_type', 'fork_turns', 'message', 'task_name']`. `model` and `reasoning_effort` are gone, and so is the models list in the description.
- **v14** reproduced exp14 and exp26 together (namespace `ultra`, `wait_agent_enabled=false`, `disable_direct_message=true`, hints `VROOT-HINT`/`VSUB-HINT`/`VMODE-HINT`, `expose_spawn_agent_model_overrides=false`). The results were the same:
  - Tools were `ultra.interrupt_agent`, `ultra.list_agents`, and `ultra.spawn_agent ['agent_type','fork_turns','message','task_name']`.
  - Root developer messages were `VROOT-HINT` and `<multi_agent_mode>VMODE-HINT</multi_agent_mode>`. The child got `VSUB-HINT` and the same mode message.
  - The configured role text has no `<multi_agent_role>` wrapper. The composed extras are also gone: "concurrency slots" appeared in 0 v14 payloads, against 1 in v01.

### 2.4 Spawn-decision prompt guidance

V1 `spawn_agent` description (default, no `usage_hint_text`). This is `multi_agents_spec.rs:692-770` (`spawn_agent_tool_description`; the guidance block is 733-768), with the same text on the wire in exp19 [verified-source + verified-experiment]. Key verbatim lines:

> "Do not spawn sub-agents unless the user or applicable AGENTS.md/skill instructions explicitly ask for sub-agents, delegation, or parallel agent work.
> Requests for depth, thoroughness, research, investigation, or detailed codebase analysis do not count as permission to spawn."

The description continues with sections "### When to delegate vs. do the subtask yourself", "### Designing delegated subtasks", "### After you delegate" and "### Parallel delegation patterns". Notable lines:

- "Call wait_agent very sparingly."
- "For code-edit subtasks, decompose work so each delegated task has a disjoint write set."
- "The key is to find opportunities to spawn multiple independent subtasks in parallel within the same round..."

If `usage_hint_text` is set, that whole guidance block is replaced (`multi_agents_spec.rs:719-725`) [verified-source].

V2 moves the policy into developer messages instead. The bundled texts are in `prompts/src/model_messages/multi_agent.rs`, but a model catalog entry can supply its own role and hint text [verified-source]. On this provider the root's `<multi_agent_role>` on the wire (v01) is catalog-sourced text. It includes lines not in the bundled file, such as "`send_message` calls may be read by a human...". `prompts/src/multi_agent_instructions.rs` then appends shared runtime guidance [verified-source + verified-experiment v01]:

- "Note that collaboration tools cannot be called from inside `functions.exec`...".
- "All agents share the same directory. ... edits made by one agent are immediately visible to all other agents."
- Wait guidance.
- "There are 4 available concurrency slots, meaning that up to 4 agents can be active at once, including you."
- "Full-history forks (`fork_turns` omitted or `\"all\"`) inherit the parent model and reasoning effort and do not accept overrides. ... set `fork_turns` to `\"none\"`."

A configured `root_agent_usage_hint_text`/`subagent_usage_hint_text` (`core/src/session/multi_agents.rs`, `resolve_usage_hints`) replaces all of this verbatim, with no `<multi_agent_role>` wrapper. An empty string suppresses the message entirely. The parts are as follows; the role and mode texts below are the bundled ones:

- **Root role.** `<multi_agent_role>You are `/root`, the primary agent in a team of agents collaborating to fulfill the user's goals. ... You will receive messages in the analysis channel in the form: Message Type: MESSAGE | FINAL_ANSWER / Task name: <recipient> / Sender: <author> / Payload: <payload text>`.
- **Subagent role.** "You are an agent in a team of agents collaborating to complete a task. ... When you provide a response in the final channel, that content is immediately delivered back to your parent agent."
- **Mode, default (explicit-request-only).** `<multi_agent_mode>Any earlier instruction enabling proactive multi-agent delegation no longer applies. Do not spawn sub-agents unless the user or applicable AGENTS.md/skill instructions explicitly ask for sub-agents, delegation, or parallel agent work.</multi_agent_mode>`
- **Mode, proactive.** It is chosen only when the effective reasoning effort is `Ultra` (`core/src/session/multi_agents.rs:94-101`). The text is `<multi_agent_mode>Proactive multi-agent delegation is active. Any earlier developer instruction requiring an explicit user request before spawning sub-agents no longer applies. This mode remains active until a later multi-agent mode developer message changes it. User requests override this hint.\n\nIf at any point you can parallelize work by delegating tasks to another agent (no matter if you are root or subagent), you should do so using collaboration tools if it could save time or improve quality.</multi_agent_mode>`
- **Override.** A configured `multi_agent_mode_hint_text`, or a catalog-supplied hint, overrides both modes and becomes `MultiAgentMode::Custom` (`multi_agents.rs:84-92`).

Live results:

- exp12 (`-c model_reasoning_effort=ultra`) captured the proactive text verbatim. The wire request carried `reasoning: {'effort': 'xhigh'}`, so "ultra" is a client-side mode plus a mapped wire effort [verified-experiment; reproduced in v06]. The mapping is not a fixed `xhigh`. `Ultra` resolves to the catalog's `multi_agent_reasoning_effort` for the model (`xhigh` for gpt-6.1-sol in `codex debug models`). Failing that it is `Max`, then the highest non-Ultra level, then `Medium` (`protocol/src/openai_models/reasoning_effort.rs:10-40`) [verified-source].
- exp13 used the same flag with the prompt "Independently investigate these three unrelated questions about this Linux machine..." and no mention of agents. The root spawned on its own: `spawn_agent {"task_name":"init_system","agent_type":"default","fork_turns":"all",...}` and `{"task_name":"python_versions",...}`, then made 8 `wait` calls [verified-experiment]. v07 reproduced the unprompted fan-out with children `pid1` and `python_versions` (`agent_type "default"`, `fork_turns "all"`). The fan-out is a model decision, so its exact shape varies between runs.
- exp14 with the "always delegate" custom hint: for "Reply with OK only." the root spawned `{"task_name":"confirm_response","fork_turns":"none","model":"global.openai.gpt-6-luna","reasoning_effort":"low"}`. It chose a cheaper model unprompted, and that breaks task delivery (2.6). It then answered `OK` without waiting [verified-experiment].

### 2.5 How results return to the parent; wait semantics

**V2** [verified-experiment exp06, trace03]:

```
function_call collaboration.wait_agent {"timeout_ms":60000}
function_call_output {"message":"Wait completed.","timed_out":false}
{"type":"agent_message","author":"/root/probe","recipient":"/root",
 "content":[{"type":"input_text","text":"Message Type: FINAL_ANSWER\nTask name: /root\nSender: /root/probe\nPayload:\nPONG"}]}
```

- New tasks reach the child as `agent_message` items: `"Message Type: NEW_TASK\nTask name: /root/probe\nSender: /root\nPayload:\n"` plus a separate `{"type":"encrypted_content","encrypted_content":"pv_..."}` part [verified-experiment].
- Intermediate child messages arrive as `Message Type: MESSAGE` (exp09 trace) [verified-experiment].
- Completion is delivered queue-only with `/*trigger_turn*/ false` (`core/src/agent/control/completion.rs:110-117`) [verified-source].
- The payload is the child's last assistant message (`session_prefix.rs:20-41`). Errors are truncated to about 900 tokens and appended with "This agent's turn failed. If you still need this agent, use the available collaboration tools to give it another task." [verified-source]
- `wait_agent` wakes on any mailbox activity from any agent. It is "wait-any-activity", not wait-for-all and not wait-for-a-specific-target. In exp13 the root needed 8 `wait` calls for 2 children [verified-experiment; spec text verified-source].
- Arriving mail preempts the parent's in-flight sampling unless `defer_mailbox_preemption` is enabled (`core/src/session/turn.rs:3150-3160`) [verified-source].

**V1** [verified-experiment exp19]:

- `spawn_agent` returns `{"agent_id":"<uuid>","nickname":"Dirac"}`.
- `wait_agent` returns the content. The **model-visible** `function_call_output` is `{"status":{"<idB>":{"completed":"FIG-12"},"<idA>":{"completed":"NO-SPAWN FIG-11"}},"timed_out":false}` (v03 trace). The `agents_states` `{"<id>":{"status":"completed","message":"KIWI-3"}}` shape quoted earlier from exp19 is the `codex exec --json` `collab_tool_call` event, not the tool output the model sees [corrected; verified-experiment v03].
- `close_agent` returns the previous status.
- The parent also receives `<subagent_notification>\n{"agent_path":"<id>","status":{"completed":"..."}}\n</subagent_notification>` user messages.
- V1 `wait` returns when any target reaches a final status, then includes the other targets that are already final (`core/src/tools/handlers/multi_agents/wait.rs:124-180`) [verified-source].

### 2.6 Encrypted V2 messages break cross-model children (this provider)

Mechanism [verified-source]:

- The V2 `message` parameters are declared `encrypted`, and the provider returns them as opaque `pv_eyJ...` tokens (seen in every V2 spawn trace).
- `agent_message_from_tool` makes a plaintext `AgentMessage` only for `ToolCallSource::DirectPlaintextMessage` or code mode (`core/src/tools/handlers/multi_agents_v2.rs:54-67`).
- `DirectPlaintextMessage` requires namespace `"collaboration"` and a present but empty `encrypted_function_args` (`core/src/tools/router.rs:69-85`).
- For non-OpenAI providers, `client.rs:1092-1110` sets `encrypted_function_args = None`, so the plaintext path cannot be taken on Bedrock.
- The `pv_` token survives as an `encrypted_content` content part of the child's `agent_message`. `ResponseItem::clear_encrypted_content` (protocol/src/models.rs:1338-1366) does not touch AgentMessage parts.

Live results [verified-experiment]:

| exp | child | model / effort | task text | child reply |
|---|---|---|---|---|
| exp10 | x1 | sol (inherited) | "Reply with exactly the secret word given here: BANANA-42" | `BANANA-42` |
| exp10 | x2 | gpt-6-luna | same | "I received an empty task payload. Please send the subtask you'd like me to handle." |
| exp10 | x3 | gpt-5.6-terra | same | "Please send the subtask details." |
| exp09 | r1 (role reviewer -> gpt-6-luna/low) | luna | run touch ... | "ROLE-REVIEWER-ACK I received an empty task payload. Please send the review target or requested task." |
| exp09 | c1 (role critic, sol/medium) | sol | "Reply with one short sentence." | "ROLE-CRITIC-ACK. I'm ready to review." (task followed) |
| exp17 | poster (board, gpt-6-luna) | luna | post BOARD-POST-77 | "I still don't have a subtask description, so I can't proceed yet." Retries via followup_task also failed |
| exp25 | e1 / e2 / e3 | sol at high / low / medium | "Reply with exactly: CHERRY-n" | `CHERRY-1`, `CHERRY-2`, `CHERRY-3` |
| exp19 (V1) | B | gpt-6-luna | "...KIWI-3" | `KIWI-3` (plaintext, works) |

Conclusions:

- Model identity matters; reasoning effort does not [verified-experiment; re-run v02 (luna/low child: "I received the task with no details. Please send the subtask when ready.", and a `followup_task` did not help) and v15 (sol/low child returned `GRAPE-63`)].
- Only tool-argument messages are encrypted. A child's FINAL_ANSWER payload reaches the parent as plaintext, and so do board `post` texts. In v10, only `spawn_agent.message`, `send_message.message` and `followup_task.message` carried `"encrypted": true` [verified-experiment v02, v10].
- That the token is decryptable only by the same model is [inferred] from this behaviour. The decryption is provider-side and not visible in the client.
- Whether the direct OpenAI provider behaves the same is untested (open question).

### 2.7 Concurrency and depth

- Defaults (`core/src/config/mod.rs:260-270`) [verified-source]:
  - `DEFAULT_AGENT_MAX_THREADS = Some(6)` (V1).
  - `DEFAULT_MULTI_AGENT_V2_MAX_CONCURRENT_THREADS_PER_SESSION = 4`.
  - V2 wait min/default/max = 10000/30000/3600000 ms.
  - `DEFAULT_AGENT_MAX_DEPTH = 1`.
  - Default V2 namespace `"collaboration"`.
- `effective_agent_max_threads` uses V2 `max_concurrent - 1` for children, so the root counts against the limit (`config/mod.rs:1716-1730`). `agents.max_concurrent_threads_per_session` is also accepted and has 1 added (`config/mod.rs:2873-2886`) [verified-source].
- V2 enforcement uses residency (`core/src/agent/control/residency.rs:187-300`) [verified-source]:
  - `residents + pending_slots >= capacity` means the slot is full.
  - When full, `reserve_slot` loops over `try_reserve_pending_slot` and `try_unload_one_resident`. Unloading skips the protected thread and `PendingInit` threads, and calls `try_evict_v2_thread`, which skips Busy threads. The evicted child's state is kept.
  - Only if nothing can be evicted does it raise `AgentLimitReached` ("agent thread limit reached", `protocol/src/error.rs:134`; wrapped as "collab spawn failed: {err}", `multi_agents_common.rs:74`).
- **exp07** used `-c features.multi_agent_v2.max_concurrent_threads_per_session=2`. The second spawn while `a` was running sleep 25 returned `collab spawn failed: agent thread limit reached`. `a` still finished with `DONE-A` [verified-experiment].
- **v04** (same cap of 2) showed both eviction and restore live [verified-experiment]:
  - `a` finished (`ALPHA-1`).
  - Spawning `b` then succeeded, because idle `a` was evicted.
  - Spawning `c` while `b` ran `sleep 20` failed with `collab spawn failed: agent thread limit reached`. `b` returned `BETA-2`.
  - A `followup_task` to the evicted `a` returned empty output, and `a` then answered `ALPHA-AGAIN`. An evicted child is restored transparently on follow-up.
- **Depth, V2.** `collab_tools_enabled` imposes no depth check for V2. It only requires that the child's model be catalog-V2 (`core/src/tools/spec_plan.rs:735-748`). In exp08, `/root/mid` spawned `/root/mid/leaf`, and `list_agents` returned `{"agents":[{"agent_name":"/root","agent_status":"running"},{"agent_name":"/root/mid","agent_status":"running"},{"agent_name":"/root/mid/leaf","agent_status":{"completed":"LEAF-OK"}}]}` [verified-experiment]. v12 reproduced this: `/root/mid/leaf` sent FINAL_ANSWER `LEAF-OK` to `/root/mid`, and the root printed `MID-OK LEAF-OK`. `exceeds_thread_spawn_depth_limit` is called only from the V1 path (`spec_plan.rs:738`, `handlers/multi_agents/spawn.rs`), never from `multi_agents_v2/spawn.rs` [verified-source]. "No depth limit" therefore rests on that source reading; live, only depth 2 was exercised. A V2 child whose model is catalog-V1 gets no collaboration tools, by the same `collab_tools_enabled` rule.
- **Depth, V1.** `exceeds_thread_spawn_depth_limit(next_depth, agent_max_depth)` applies. At the default depth 1, children have no collab tools: exp19 child A answered `MANGO-9\nNO-SPAWN`. In exp22, `-c agents.max_depth=2` let the child spawn a grandchild, and the answer was `MID-V1 LEAF-V1` [verified-experiment].
- **Shared token cap.** `rollout_budget` (features/src/feature_configs.rs:423-441: `limit_tokens`, `enforce_limit`, `reminder_at_remaining_tokens`, token weights) is a shared token budget across the agent tree that ends with SessionBudgetExceeded [verified-source; not run live].

### 2.8 Agent roles

- **Built-ins** (`core/src/agent/role.rs:345-405`) [verified-source]:
  - `default` ("Default agent.").
  - `explorer`, which has an embedded `explorer.toml` and a description beginning "Use `explorer` for specific codebase questions. Explorers are fast and authoritative.". The embedded `core/assets/agent/builtins/explorer.toml` is 0 bytes, so `explorer` adds no config or instructions beyond its description [verified-source].
  - `worker` ("Use for execution and production work. ... Always tell workers they are **not alone in the codebase**...").
  - `awaiter` is commented out ("Awaiter is temp removed").
- **Defining a role** [verified-experiment exp09]:
  - (a) A file `$CODEX_HOME/agents/<name>.toml` with `name`, `description` and `developer_instructions`, optionally `nickname_candidates`, `model`, `model_reasoning_effort`. The file schema is `RawAgentRoleFileToml` = optional `name`/`description`/`nickname_candidates` plus a flattened `ConfigToml` with `deny_unknown_fields` (`agent-roles/src/agent_role_config.rs:22-28`) [verified-source].
  - (a') Roles are loaded per config layer, from each layer's `agents` table and its `<config_folder>/agents/` directory (recursive `*.toml`, `agent-roles/src/loader.rs:38-78`). A trusted project's `.codex/agents/projrole.toml` was discovered live in v05, and the child answered "PROJ-ACK OK" [verified-source + verified-experiment v05].
  - (b) Inline via `-c 'agents.critic.description="..."' -c 'agents.critic.config_file="/abs/critic.toml"'`.
  - Once user-defined roles exist, `spawn_agent` gains `agent_type`. The built-ins alone do not add it (see 2.2).
- **What a role may override** (`role.rs:69-126`) [verified-source]:
  - `developer_instructions`, `model`, `model_reasoning_effort`, `model_reasoning_summary`, `model_verbosity`, `personality`, `service_tier`.
  - `features` only to switch off ShellTool/Apps/Plugins/MemoryTool/RequestPermissionsTool.
  - `skills` only to switch them off.
  - Nothing else is copied, so `sandbox_mode`/`approval_policy` in a role file are dropped.
  - Even apart from that, `apply_spawn_agent_runtime_overrides` (`core/src/agent/child_config.rs`) copies the parent turn's `approval_policy`, `approvals_reviewer`, `cwd` and permission profile onto the child after the role is applied. This is the source-level reason the child keeps the parent's sandbox [verified-source].
  - In V2, `features.multi_agent_v2.subagent_developer_instructions` replaces the inherited developer instructions. `agents.default_subagent_model`/`default_subagent_reasoning_effort` apply when the spawn call names none [verified-source].
- **Observed** [verified-experiment]:
  - exp09: r1 ran `global.openai.gpt-6-luna` at `{'effort': 'low'}`, c1 ran sol at `medium`.
  - Role `developer_instructions` arrive as their own developer message (`DEV: You are the CRITIC role. Always begin your final answer with the token ROLE-CRITIC-ACK.`). The ACK tokens appeared in both replies.
  - exp11: role `writer` with `sandbox_mode = "danger-full-access"` and `approval_policy = "never"` still got `touch: cannot touch '/tmp/cxu-scratch-multiagent/work/role-write-test': Read-only file system`, identical to the root's own attempt.
  - v05 reproduced this under `-s read-only`. Role `critic` (`model_reasoning_effort = "low"`, `sandbox_mode = "danger-full-access"`, `approval_policy = "never"`) ran at `{'effort':'low'}` with its developer text. It answered "CRITIC-ACK ... touch: cannot touch '/tmp/cxu-scratch-ma-verify/work/critic-write-test': Read-only file system", and no file was created. The wire `agent_type` description listed critic with "- This role's reasoning effort is set to `low` and cannot be changed.", followed by projrole, default, explorer and worker.
- **Hooks see the role.** `SubagentStart`/`SubagentStop` hook payloads carry `agent_type` (hooks/src/schema.rs:550-622). The hook `matcher` is applied to it (`hooks/src/events/stop.rs:60-64` `matcher_input` -> `agent_type`; `hooks/src/events/session_start.rs:77`) [verified-source; `agent_type: 'default'` seen in exp21 payload].

### 2.9 Context forking

- **V2 `fork_turns`** accepts only `"all"` (default) or `"none"`. **V1 `fork_context`** is a bool [verified-source spec; verified-experiment wire].
- **`fork_turns:"all"`.** The child request contains the entire parent history. It is followed by the developer message from `core/src/agent/history.rs:437`: "You are now a newly spawned child agent. The preceding conversation is inherited parent context. Follow your own role, identity, and task below; earlier identities, tasks, and action-specific approvals belong to your ancestors. Inherited tool calls are historical records; live tool sessions and process handles are not inherited. Report your result to your parent." After that come the child `<multi_agent_role>`, the mode message, and the NEW_TASK `agent_message` [verified-experiment trace09/exp13].
- **`fork_turns:"none"`.** The child gets a fresh context with the base instructions, its role/dev messages, env context and NEW_TASK [verified-experiment].
- **Relevant flags** [verified-source]:
  - `preserve_fork_prefix` (default true) keeps the parent prefix byte-identical for cache reuse (feature_configs.rs:330-333).
  - `subagent_default_context_limits` makes each child use its own model's context window and auto-compaction threshold. It clears the inherited `model_context_window` and the auto-compact limit to `None` (`core/src/agent/child_config.rs:136-140`); that the child's model defaults then apply is [inferred] from the `None` reset.

### 2.10 Structured output from sub-agents

- **`codex exec --output-schema`** (help: "Path to a JSON Schema file describing the model's final response shape") constrains only the root request.
  - In exp20 (`--output-schema /tmp/cxu-scratch-multiagent/schema.json`, schema `{"answer": string}`) the root returned `{"answer":"PONG"}`.
  - The child request had only `text: {"verbosity":"low"}` and no `format`.
  - v13 reproduced this. Root requests 4, 12 and 22 carried `text.format = {'type':'json_schema','strict':True,...}`. The child request 13 (it holds the `/root -> /root/probe` NEW_TASK) had `{'verbosity':'low'}` only. The root printed `{"answer":"PONG"}`.
  - Neither V1 nor V2 spawn tools have a schema parameter.
  - [verified-experiment; verified-source]
- **A `SubagentStop` hook can enforce a child schema** [verified-experiment exp21]. Hook config is `$CODEX_HOME/hooks.json` (scratch home `codexhome-hooks`, run with `--dangerously-bypass-hook-trust`, my own hook only):

  ```json
  {"hooks":{"SubagentStop":[{"hooks":[{"type":"command","command":"python3 -I /tmp/cxu-scratch-multiagent/tools/subagent_stop_gate.py"}]}]}}
  ```

  The gate script prints `{"decision":"block","reason":"SCHEMA-GATE: your final answer must be ONLY a JSON object {\"verdict\": \"PASS\"|\"FAIL\", \"notes\": string}..."}` unless `last_assistant_message` parses as that JSON. Logged hook inputs:

  ```
  {... 'hook_event_name': 'SubagentStop', 'stop_hook_active': False, 'agent_type': 'default', 'last_assistant_message': 'Hello!'}
  {... 'hook_event_name': 'SubagentStop', 'stop_hook_active': True,  'agent_type': 'default', 'last_assistant_message': '{"verdict":"PASS","notes":"Hello!"}'}
  ```

  - The child was re-prompted with a `<hook_prompt hook_run_id="subagent-stop:0:...hooks.json">SCHEMA-GATE: ...</hook_prompt>` user message.
  - The parent received one FINAL_ANSWER, and the root printed `{"verdict":"PASS","notes":"Hello!"}`.
  - Payloads also include `agent_id`, `agent_transcript_path`, `transcript_path`, `cwd`, `model`, `permission_mode`. In a SubagentStop payload, `transcript_path` is the **parent's** rollout file and `agent_transcript_path` is the child's (`core/src/hook_runtime.rs` `run_turn_stop_hooks`; v08 logged two different rollout files) [verified-source + verified-experiment v08].
  - **v08 re-run** used my own gate `tools/gate.py` in `/tmp/cxu-scratch-ma-verify/codexhome-hooks/hooks.json` with `--dangerously-bypass-hook-trust`. The result was identical [verified-experiment]:
    - Gate log: first `stop_hook_active: false, last_assistant_message: "Hello, nice to meet you!"`, then `stop_hook_active: true, last_assistant_message: "{\"verdict\":\"PASS\",\"notes\":\"Hello, nice to meet you!\"}"`.
    - The child saw `<hook_prompt hook_run_id="subagent-stop:0:/tmp/cxu-scratch-ma-verify/codexhome-hooks/hooks.json">GATE-V: ...</hook_prompt>`.
    - The root got exactly one FINAL_ANSWER, carrying the JSON.
  - **No built-in bound on re-prompts.** In `core/src/session/turn.rs:752-788`, a block with a prompt records the `hook_prompt`, sets `stop_hook_active = true` and `continue`s the loop. No counter or limit exists, and no `max`/`limit` identifier for stop-hook continuation turns up in `core/src` or `hooks/src`. The hook must bound retries itself, for example by giving up once `stop_hook_active` is true. A block with no reason is ignored with the warning "Stop hook requested continuation without a prompt; ignoring the block." [verified-source; not exercised live with a never-satisfied gate].
- **`SubagentStart`** can inject `additionalContext` (hooks/src/schema.rs:410-425) [verified-source; not run live].

### 2.11 Message board (`agent_message_board`)

- **What it is.** "Enable shared discussion tools for an agent tree." (features/src/lib.rs:262). The stage is UnderDevelopment [verified-source].
  - `core/src/agent_message_board.rs:1-4`: "The shared board library owns storage; the extension owns tools. This adapter never starts or restores recipients and never queues a notification for an idle agent."
  - Storage is SQLite at `$CODEX_HOME/agent_message_board_1.sqlite`, with tables `channels`, `posts`, `subscriptions`, `subscription_opt_outs`, `board_templates`, `deleted_boards`. After exp18 it held 2 channels, 1 post and 3 subscriptions.
  - In-memory and remote variants exist via `message_board_in_memory` / `message_board_remote`.
  - [verified-experiment, read-only sqlite inspection]
- **Activation requirements** [verified-experiment]:
  - exp15: `--enable agent_message_board` alone added no tools (the version is catalog-derived, and install requires `Feature::MultiAgentV2`).
  - exp16: `--enable multi_agent_v2 --enable agent_message_board` failed upstream with `Invalid Value: 'tools'. Function 'collaboration.create_channel' is not allowed in reserved namespace 'collaboration'.`
  - exp17/18: adding `-c 'features.multi_agent_v2.tool_namespace="team"'` works.
  - v09 and v10 reproduced both outcomes. v09 (`--enable multi_agent_v2 --enable agent_message_board`) gave rc=1 and `turn.failed` with "Invalid Value: 'tools'. Function 'collaboration.create_channel' is not allowed in reserved namespace 'collaboration'." (an upstream `invalid_request_error`). In v10 (`tool_namespace="team"`), a same-model `/root/poster` posted `BOARD-V-55` to channel `verify`, and the root printed "Post text: `BOARD-V-55`\nAuthor: `/root/poster`". The `team.post` `text` param is not encrypted.
- **Team namespace tools** (exp17 wire, `/tmp/cxu-scratch-multiagent/exp17-team-namespace.json`): `create_channel(channel_name*, description, subscribe)`, `get_channels`, `list_threads(channel_name*)`, `post(text*, channel_name|new_channel_name|thread_id, agents_to_notify)`, `read_post(message_id*)`, `read_thread(thread_id*)`, `search_posts`, `subscribe`, `unsubscribe`, plus the six V2 tools. Selected verbatim descriptions:
  - post: "Start a thread in an existing or new channel, or reply using the first post's message ID as thread_id. Exactly one destination is required. Posting subscribes you to the thread unless you previously unsubscribed. agents_to_notify sends a one-time notification without subscribing recipients or starting idle agents. Returns metadata, not the post text."
  - subscribe: "... Notifications only reach agents with a running turn; missed notifications are not saved."
- **exp18 (same model)**: the root printed "Post text: `BOARD-POST-77` | Author: `/root/poster` | Poster's final answer: `DONE`". The `text` field is not encrypted [verified-experiment].
- **exp17 (poster on gpt-6-luna)**: the board itself worked, but the spawn task was unreadable (2.6) [verified-experiment].

### 2.12 Remaining in-scope features

- **`wake_on_agent_messages`** ("Allow agent messages to wake idle root sessions after a completed turn.", UnderDevelopment). It is gated in `core/src/session/handlers.rs:95,490`, `core/src/tasks/mod.rs:486,947` and `core/src/session/turn_input.rs:786` [verified-source]. In `codex exec` it does not keep the process alive. exp24 (`--enable wake_on_agent_messages`, root told not to wait) gave `rc=0 elapsed=7s`. The child `slow` received its NEW_TASK (request 15) but never ran `sleep 40`, and no FINAL_ANSWER was produced [verified-experiment]. It is presumably useful only in long-lived hosts (TUI/app-server) [inferred].
- **`multi_agent_v2_dynamic_tools`**: "Inherit client-defined dynamic tools in fresh V2 subagents." (`core/src/agent/control/spawn.rs:102`). Dynamic tools are an app-server concept. exp15 showed no tool change under exec [verified-source; verified-experiment for no change].
- **`subagent_thread_environments`**: "Inherit configured thread environments instead of temporary turn selections." (`core/src/session/mod.rs:2211,4143`). No exec-visible change in exp15 [verified-source; verified-experiment].
- **`subagent_default_context_limits`**: see 2.9 [verified-source].
- **`runtime_agent_instances`**: "Ephemeral OpenAI runtimes: composite registration and per-request assertions." (`runtime-agent-instance/src/lib.rs:1`). Its config is `{enabled, mode}`. It is OpenAI-backend runtime auth/registration, not an orchestration primitive [verified-source]. It is not relevant to codex-ultra on Bedrock [inferred].
- **Warning.** exp15 printed "Under-development features enabled: agent_message_board, multi_agent_v2_dynamic_tools, subagent_default_context_limits, subagent_thread_environments, wake_on_agent_messages ..." [verified-experiment].

### 2.13 Lifecycle and isolation

- **exp23 (no wake flag)**: prompt "Spawn one sub-agent task_name slow ... 'Run the shell command sleep 40, then reply SLOW-DONE.' Do NOT wait for it. Immediately end your turn by replying SPAWNED." The output was `rc=0 elapsed=8s` with root text `SPAWNED`. The trace shows the child's first request and nothing after it. So **an exec root that does not wait abandons its children** [verified-experiment]. exp24 repeated this with the wake flag.
- **v11/v16 re-run**, without and with `--enable wake_on_agent_messages`, under `-s workspace-write`. The child task was "sleep 30 && touch slow-done". Both runs gave `rc=0 elapsed=8`. 40-45 s later `slow-done` did not exist. The child's trace ends in `{"type":"turn_aborted","reason":"interrupted"}` right after the root's `task_complete`/`shutdown_complete`. The child is interrupted at shutdown, not left running in the background [verified-experiment].
- **Shared filesystem.** All agents share the root cwd and sandbox. There is no per-child worktree. The V1 guidance's "edit files directly in its forked workspace" refers to forked *history*, not a separate checkout [verified-source spec_plan / spawn; verified-experiment exp11, same read-only sandbox].
- **Worktrees per session only.** `codex exec --worktree` ("Run the session in a new managed Git worktree") is per-session (`exec/src/lib.rs`), so isolation between implementers requires separate `codex exec` processes [verified-experiment `codex exec --help`; verified-source].

### 2.14 Gap analysis vs Claude Code's deterministic workflow runtime

CC strings come from `/tmp/cxu-research/cc-workflow-runtime.js` (see report 01) [verified-source]:

- `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS`, logged as "workflow: concurrent agent gate = ...".
- `Per-agent results: ${i}/journal.jsonl — one {"type":"result",...} line per completed agent with its full return value.`
- "To resume after editing the script, call: Workflow({scriptPath: '...', resumeFromRunId: '...'})"
- `StructuredOutput` (47 occurrences).
- A prior CC run record (`~/.claude/projects/-home-mludvig-src-tabcorp/.../workflows/wf_2ed2a719-5fe.json`) has keys `runId, script, scriptPath, result, agentCount, logs, durationMs, phases, status, totalTokens, totalToolCalls`.

| capability | CC workflow runtime | Codex native (V1/V2) |
|---|---|---|
| Who orchestrates | Deterministic JS script | The model, inside one turn [verified-source, all spawn/wait are model tools] |
| Barrier / wait-all | Script awaits promises | V2 wait = any mailbox activity, no target filter. V1 wait = any of targets [verified-experiment exp06, exp13; verified-source] |
| Per-agent schema | StructuredOutput enforced per agent | None. Achievable via SubagentStop hook gate (single global matcher by agent_type) [verified-experiment exp21] |
| Journal / resume | journal.jsonl + resumeFromRunId | None for orchestration. Only session rollouts (`codex exec resume`) and traces [verified-source; inferred no orchestration journal] |
| Concurrency cap | env var gate | `max_concurrent_threads_per_session` / `agents.max_threads` [verified-experiment exp07] |
| Depth cap | script-defined | V1 `agents.max_depth`. V2 none [verified-experiment exp08, exp22] |
| Token cap | per-run totals | `rollout_budget` shared tree budget [verified-source] |
| Cross-model agents | yes | V2 broken on this provider. V1 fine [verified-experiment] |
| Isolation | per-agent worktree options | process-level `--worktree` only [verified-source] |
| Loop-until-dry | script loop | model must decide; nothing enforces it [inferred] |

## 3. Claim register

| # | claim | tag | evidence |
|---|---|---|---|
| C1 | gpt-6.1-sol gets V2 `collaboration` tools by default | verified-experiment | exp04, v01 wire |
| C2 | `model_catalog_json` with `multi_agent_version:"v1"` forces V1 | verified-experiment | exp19, v03 wire `multi_agent_v1.*` |
| C3 | V2 wait returns no content; result arrives as FINAL_ANSWER agent_message | verified-experiment | exp06, v02, v08 |
| C4 | V1 wait returns final message content (model-visible shape `{"status":{id:{"completed":text}},"timed_out":false}`; `agents_states` is the exec-event shape) | verified-experiment | exp19, v03 (shape corrected) |
| C5 | V2 `message` fields are encrypted | verified-source + experiment | spec :217/:250/:656; `pv_` tokens in traces |
| C6 | Cross-model V2 children cannot read tasks; same-model at any effort can | verified-experiment | exp09, exp10, exp17, exp25, v02, v15 |
| C7 | Decryption is bound to the model on the provider side | inferred | pattern of C6 |
| C8 | V2 cap = max_concurrent-1 children; error text "agent thread limit reached" | verified-experiment | exp07, v04 |
| C9 | V2 evicts idle finished residents before failing; evicted child restores on followup_task | verified-experiment + source | v04; residency.rs:187-300 |
| C10 | V2 has no depth limit (source; depth 2 live); V1 default depth 1, configurable | verified-experiment + source | exp08, exp19, exp22, v03, v12; spec_plan.rs:735-748 |
| C11 | Roles apply model/effort/dev-instructions; sandbox/approval ignored | verified-experiment + source | exp09, exp11, v05; role.rs:69-126; child_config.rs runtime overrides |
| C12 | `ultra` effort turns on proactive delegation text; wire effort = catalog `multi_agent_reasoning_effort` (xhigh for sol) | verified-experiment + source | exp12, exp13, v06, v07; reasoning_effort.rs:10-40 |
| C13 | Hint-text knobs replace role/mode developer messages verbatim (no wrapper, composed extras dropped) | verified-experiment | exp14, v14 |
| C14 | `expose_spawn_agent_model_overrides=false` removes model/effort params | verified-experiment | exp26, v14 |
| C15 | `--output-schema` is root-only | verified-experiment | exp20, v13 |
| C16 | SubagentStop `decision:block` re-prompts child; parent sees gated answer only; no Codex-side retry bound | verified-experiment + source | exp21, v08; turn.rs:752-788 |
| C17 | Board needs v2 + board flags + non-`collaboration` namespace; works, plaintext | verified-experiment | exp15, exp16, exp18, v09, v10 |
| C18 | exec exits at root turn end; running children are interrupted (`turn_aborted` reason `interrupted`), even with wake flag | verified-experiment | exp23, exp24, v11, v16 |
| C19 | All agents share cwd/sandbox; isolation only via per-process `--worktree` | verified-source + experiment | exp11; exec --help |
| C20 | rollout_budget gives a shared tree token budget | verified-source | feature_configs.rs:423-441 |
| C21 | runtime_agent_instances is OpenAI runtime auth, not orchestration | verified-source | runtime-agent-instance/src/lib.rs |
| C22 | wake_on_agent_messages helps only long-lived hosts | inferred | exp24, v16 + gating sites |
| C23 | V1 child prompts/results appear in `codex exec --json` collab events; V2 child results do not | verified-experiment | v03 vs v08/v12 |
| C24 | `agent_type` is exposed only with user-defined roles; roles also load from trusted project `.codex/agents/` | verified-experiment + source | v01, v05; spec_plan.rs:1494,1586; loader.rs:75-78 |

## 4. Implications for codex-ultra

1. **Use an external deterministic driver.** Run a script that launches `codex exec --json` processes, one per agent or phase. Native V2 has no wait-all barrier, no per-agent schema, no journal/resume and no caps outside the model's control. The script owns phases, barriers (process join), fan-out width, loop-until-dry termination, and a JSONL journal of each agent's final output for resume. Use native in-session spawning at most as an optional "inner" fan-out inside one agent.
2. **Structured output per agent.** For a top-level agent process, use `codex exec --output-schema <file>` (validated root output, read from the `--json` stream). For native children, use a `SubagentStop` hook gate in a codex-ultra-owned CODEX_HOME. It blocks until `last_assistant_message` validates, which reproduces CC's StructuredOutput loop. Codex imposes no retry bound (2.10). The hook itself must cap retries, e.g. by counting per `agent_id` or giving up once `stop_hook_active` is true, to avoid infinite loops.
3. **Do not mix models in native V2 on this provider.** Options:
   - (a) Keep native children on the parent's model. Set `features.multi_agent_v2.expose_spawn_agent_model_overrides=false` and avoid roles that pin a different model. In exp14 the model picked gpt-6-luna on its own.
   - (b) Force V1 with a codex-ultra-owned `model_catalog_json`. V1 has plaintext messages, `wait_agent` returns content, and depth is set by `agents.max_depth`.
   - (c) Use one `codex exec -m <model>` process per agent in the external driver. This is the preferred option, because it sidesteps encryption entirely.
   - (d) Pass bulky context through files or the board (plaintext), not spawn messages.
4. **Aggressive delegation is config-only.** Use `-c model_reasoning_effort=ultra`, or set `features.multi_agent_v2.multi_agent_mode_hint_text` / `root_agent_usage_hint_text` / `subagent_usage_hint_text` to codex-ultra's own orchestration policy. Raise `features.multi_agent_v2.max_concurrent_threads_per_session` (it counts the root) for wider in-session fan-out.
5. **Permissions differ per agent only per process.** Roles cannot change sandbox or approvals. A read-only critic and a write-enabled implementer must be separate `codex exec` invocations with different `-s/--sandbox` flags.
6. **Isolate implementers.** Give each parallel implementer its own `codex exec --worktree` process, or a driver-managed `git worktree` passed as `-C`. Merge in a driver step. Native children all write to the same cwd.
7. **Native children never outlive the exec turn.** If native spawning is used inside an agent, its prompt (or a Stop hook) must force waiting for every child before the turn ends. Otherwise children are abandoned silently (exp23/24).
8. **Caps.** Express concurrency as driver-side process limits. Express token caps with `features.rollout_budget` per process (tree-wide) and/or driver accounting from `turn.completed.usage` in the `--json` stream.
9. **Roles as prompt packs.** `$CODEX_HOME/agents/*.toml` (or `-c agents.<n>.config_file=...`) lets a codex-ultra CODEX_HOME ship researcher, planner, critic, verifier and implementer roles. Each sets developer_instructions and effort, plus model only when V1 or same-model. SubagentStop/SubagentStart hook matchers can target them by `agent_type`.
10. **Message board is optional and fragile.** It is UnderDevelopment and needs a renamed namespace, so it is not a foundation. A driver-owned shared directory (files/JSONL) gives the same cross-agent blackboard deterministically.

## 5. Open questions

1. Does cross-model V2 encrypted delivery also fail on the direct OpenAI provider (`is_openai()`, where `encrypted_function_args` is kept and the plaintext path may apply)? Not testable here.
2. Can `ToolCallSource::DirectPlaintextMessage` be reached from a normal model turn on any provider? It needs namespace `collaboration` and empty-but-present `encrypted_function_args`.
3. Is the V1 surface (`multi_agent_v1`, forced via `model_catalog_json`) supported long-term, or will catalogs and future releases remove it?
4. How does `rollout_budget` behave live? This covers the exact accounting with `sampling_token_weight`/`prefill_token_weight`, reminder text, and whether `SessionBudgetExceeded` ends the exec process cleanly.
5. Under load, how do `interrupt_agent`, `followup_task`, and V2 residency eviction behave? *Partly answered:* an evicted idle child does restore transparently on `followup_task` (v04, 2.7). `interrupt_agent` under load remains untested.
6. Does `wake_on_agent_messages` keep a TUI/app-server root alive to receive late results, and could `codex exec resume` pick up abandoned children?
7. Is a `SubagentStop` block loop bounded by Codex itself (a max re-prompt count), or must the hook enforce the bound? *Answered from source:* there is no Codex-side bound (`turn.rs:752-788`), so the hook must enforce it (2.10). It was not exercised live with a never-satisfied gate.
8. Does `multi_agent_v2_dynamic_tools` let an app-server host inject custom orchestration tools (for example a driver-backed "barrier" tool) into children? It was not exercised under exec.

## Verification (adversarial pass)

Method: claims were re-checked against `/tmp/cxu-src/codex/codex-rs` (tag rust-v0.167.1, read-only) and by fresh live runs v01-v16. Scratch tree: `/tmp/cxu-scratch-ma-verify`. CODEX_HOME was `codexhome` (or `codexhome-hooks` for v08), cwd `work`. Command form:

```
CODEX_HOME=/tmp/cxu-scratch-ma-verify/codexhome CODEX_ROLLOUT_TRACE_ROOT=/tmp/cxu-scratch-ma-verify/traceNN \
  timeout N codex exec --skip-git-repo-check --json [FLAGS] "<prompt>" < /dev/null > vNN.jsonl 2> vNN.err
```

Traces were read with `python3 -I /tmp/cxu-scratch-ma-verify/tools/dump.py <trace> {tools|dev|calls}`. A live result was preferred over source wherever both existed.

| claim | result | evidence |
|---|---|---|
| C1 V2 `collaboration` default on sol | confirmed | v01 ("Reply with OK only."): wire tools `collaboration.{followup_task, interrupt_agent, list_agents, send_message, spawn_agent[fork_turns,message,model,reasoning_effort,task_name; req task_name,message], wait_agent[timeout_ms]}`. No `agent_type` (no user roles). Precedence re-read at config/mod.rs:1687-1714. |
| C2 catalog `v1` forces V1 | confirmed | v03 `-c 'model_catalog_json="/tmp/cxu-scratch-ma-verify/catalog-v1.json"'`: `multi_agent_v1.{close_agent, resume_agent, send_input, spawn_agent[fork_context,items,message,model,reasoning_effort], wait_agent[targets,timeout_ms]}`. spawn output `{"agent_id":"01a1d22c-...","nickname":"Locke"}`. |
| C3 V2 wait has no content | confirmed | v02/v08: `wait_agent` output `{"message":"Wait completed.","timed_out":false}`. The result arrives as `agent_message` "Message Type: FINAL_ANSWER ... Payload:\n{...}". |
| C4 V1 wait returns content | **corrected** (shape) | The model-visible v03 output is `{"status":{"<idB>":{"completed":"FIG-12"},"<idA>":{"completed":"NO-SPAWN FIG-11"}},"timed_out":false}`. The report's `agents_states {status,message}` is the `codex exec --json` `collab_tool_call` event shape. Also added: V1 child results are visible in the exec JSON stream, while V2's are not (v08/v12 `agents_states: {}`). |
| C5 V2 messages encrypted | confirmed | v01 tool JSON has `"encrypted": true` on spawn/send_message/followup_task `message`. v10 shows only those 3 params encrypted, not `team.post.text`. `pv_eyJ...` args appear in every V2 spawn. Source: multi_agents_spec.rs:217/250/656. |
| C6 cross-model fails, same-model any effort works | confirmed | v02: luna/low child replied "I received the task with no details. Please send the subtask when ready.", and a followup_task did not help. The same-model child replied `PLUM-71`. v15: sol at `{'effort':'low'}` replied `GRAPE-63`. |
| C7 provider-side model-bound decryption | unverifiable (still [inferred]) | Decryption is not visible client-side. The pattern is consistent with C6. |
| C8 V2 cap and error text | confirmed | v04 `-c features.multi_agent_v2.max_concurrent_threads_per_session=2`: spawn `c` while `b` was busy gave `collab spawn failed: agent thread limit reached`. Source: protocol/src/error.rs:134, multi_agents_common.rs:74, config/mod.rs:1716-1730. |
| C9 eviction before failure | confirmed, upgraded to experiment | v04: after `a` finished, spawn `b` succeeded (a evicted). A `followup_task` to `a` returned empty output, then `a` answered `ALPHA-AGAIN`. Open Q5 is partly answered. |
| C10 depth | confirmed, with a nuance | v03: V1 depth-1 child answered `NO-SPAWN FIG-11`. v12: V2 `/root/mid/leaf` returned `LEAF-OK` and the root printed `MID-OK LEAF-OK`. "No limit" for V2 rests on the source: `exceeds_thread_spawn_depth_limit` is used only by V1 (spec_plan.rs:738). Only depth 2 was tested live. |
| C11 roles: model/effort/dev text yes, sandbox no | confirmed | v05 `-s read-only`: critic role ran at `{'effort':'low'}` with its developer text and answered "CRITIC-ACK ... Read-only file system". No file was created despite `sandbox_mode="danger-full-access"`. Added: trusted project `.codex/agents/projrole.toml` discovered ("PROJ-ACK OK"); `agent_type` appears only with user roles (spec_plan.rs:1494,1586); runtime overrides copy approval/cwd/permission profile after the role (child_config.rs). |
| C12 ultra -> proactive + xhigh | confirmed, mechanism refined | v06 `-c model_reasoning_effort=ultra`: wire `reasoning: {'effort': 'xhigh'}` and the proactive `<multi_agent_mode>` text verbatim. v07: an unprompted spawn of `pid1` and `python_versions`. `xhigh` comes from the catalog `multi_agent_reasoning_effort`, falling back to Max (reasoning_effort.rs:10-40). It is not a hard-coded xhigh. |
| C13 hint texts verbatim | confirmed | v14: root developer messages `VROOT-HINT` and `<multi_agent_mode>VMODE-HINT</multi_agent_mode>`, child `VSUB-HINT`, tools `ultra.{interrupt_agent,list_agents,spawn_agent}` (no wait/send/followup). The composed extras disappear (0 payloads containing "concurrency slots", against 1 in v01). |
| C14 model overrides hidden | confirmed | v14 `expose_spawn_agent_model_overrides=false`: `ultra.spawn_agent ['agent_type','fork_turns','message','task_name']`. |
| C15 `--output-schema` root-only | confirmed | v13: root requests 4/12/22 had `text.format` json_schema strict. Child request 13 (with the NEW_TASK) had `{'verbosity':'low'}` only. Output `{"answer":"PONG"}`. |
| C16 SubagentStop gate | confirmed, plus no bound | v08 (my own `tools/gate.py`, `--dangerously-bypass-hook-trust`): gate log showed `stop_hook_active` false then true, the `<hook_prompt hook_run_id="subagent-stop:0:...">GATE-V...` re-prompt, and one FINAL_ANSWER carrying the JSON. turn.rs:752-788 has no retry counter, so open Q7 is answered (the hook must bound it). `transcript_path` is the parent rollout; `agent_transcript_path` is the child's. |
| C17 message board | confirmed | v09: `Function 'collaboration.create_channel' is not allowed in reserved namespace 'collaboration'.` (rc=1). v10 `tool_namespace="team"`: 9 board tools plus 6 V2 tools, and the post `BOARD-V-55` was read back with author `/root/poster`. |
| C18 exec abandons children | confirmed, refined | v11/v16 (with and without wake flag): rc=0 at 8 s. `slow-done` was never created. Child trace `{"type":"turn_aborted","reason":"interrupted"}`. The children are actively interrupted at shutdown. |
| C19 shared cwd/sandbox; `--worktree` per process | confirmed | v05 read-only child. Composed V2 role text says "All agents share the same directory". `codex exec --help`: "--worktree  Run the session in a new managed Git worktree". |
| C20 rollout_budget | unverifiable (source only) | feature_configs.rs:423-441 fields re-read. Not run live. |
| C21 runtime_agent_instances | confirmed (source) | features/src/lib.rs:2321 UnderDevelopment. runtime-agent-instance/src/lib.rs:1 doc string. |
| C22 wake flag only for long-lived hosts | unverifiable (still [inferred]) | v16 confirms it does not help `codex exec`. TUI/app-server not tested. |
| Line citations (2.4) | **corrected** | V1 description is `multi_agents_spec.rs:692-770`, not 692-790 (V2's starts at 772). The usage_hint replacement is at 719-725, not 722-728. |
| `agent_type` "only when roles exist" | **corrected** (precision) | Built-in roles always exist. The param appears only with user/project-defined roles (v01 vs v05; spec_plan.rs:1494,1586). |

Omissions added in place:

- The exec-JSON visibility difference (V1 vs V2).
- Catalog-sourced and composed V2 role text.
- The Ultra effort mapping.
- Plaintext final answers.
- V2 spawn validation errors, and the V1 full-fork + `agent_type` error.
- V1 tools Deferred under tool search.
- `[agents]` keys (`max_threads` alias, `default_subagent_*`, `interrupt_message`, `max_depth` "Ignored by V2", no-op `job_max_runtime_seconds`).
- Removed features (`enable_fanout`, `multi_agent_mode`).
- Project/per-layer role discovery.
- Empty `explorer.toml`.
- The models-list cap of 5.
- Child runtime overrides.
- The SubagentStop transcript-path semantics.

Not re-run in this pass (kept on original evidence): exp22 V1 `max_depth=2`, exp15 dynamic-tools/thread-environments no-op, and exp09 inline `-c agents.<n>.config_file` roles.
