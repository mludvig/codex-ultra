# 07 - Prior art and official guidance

Research for codex-ultra: existing projects that add orchestration, sub-agent or loop modes to Codex CLI (and the Claude Code analogues), what OpenAI and Anthropic officially say, and the known pitfalls, reproduced where possible.

**Environment.**
- Codex: codex-cli 0.167.1, binary `~/.codex/packages/standalone/releases/0.167.1-x86_64-unknown-linux-musl/bin/codex`.
- Host: Linux 6.18 WSL2 x86_64.
- Model and provider: model `global.openai.gpt-6.1-sol` via `model_provider = "amazon-bedrock-runtime"`, authenticated with AWS SSO.
- Scratch locations:
  - `CODEX_HOME=/tmp/cxu-scratch-priorart/codexhome`, which is a copy of `~/.codex/config.toml` with every `[mcp_servers.*]` and `[hooks.*]` table removed and no `hooks.json`.
  - Experiments ran in `/tmp/cxu-scratch-priorart/work`.
- Read-only sources:
  - Codex source: `/tmp/cxu-src/codex`, tag `rust-v0.167.1` (commit `0a94398f`).
  - Cloned repos: `/tmp/cxu-scratch-priorart/repos/`.
  - Fetched docs: `/tmp/cxu-scratch-priorart/web/`.

**Evidence tags.**
- `[verified-source]`: read in source code, official docs or a cloned repo, with a file:line or URL given.
- `[verified-experiment]`: reproduced here. Commands are in Appendix A.
- `[inferred]`: my reasoning, not directly observed.

---

## 1. TL;DR

1. **OpenAI's multi-agent guidance says model-driven delegation is the wrong tool for a deterministic graph.**
   - The guide is about the **Responses API's hosted multi-agent feature** (`multi_agent.enabled`, `client.beta.responses`), not Codex CLI. It lists "You require a fixed, deterministic execution graph" under "Prefer one agent when". Applying it to Codex is an analogy. [verified-source; the transfer to Codex is inferred]
   - The Codex docs say local Codex delegates only "when you ask directly or when applicable `AGENTS.md` or skill instructions request it". But in the 0.167.1 binary, `-c model_reasoning_effort=ultra` switches on proactive delegation: the request carries the "Proactive multi-agent delegation is active" developer text, and the wire effort is `xhigh`. The docs lag the binary here. [verified-source + verified-experiment, see Verification V4]
   - Either way, a deterministic order still has to come from code outside the model. [inferred]
2. **OpenAI has not committed to a native workflow feature.**
   - On issue #24721 ("User-Defined Codex Workflows") an OpenAI maintainer replied: "How is this different than a skill that references other skills?"
   - A community reply says the gap "is **ownership of control flow**".
   - #25446 (a declarative-workflows prototype) is still open. [verified-source]
3. **The pattern that has actually been built for deterministic control is an external script runtime driving `codex app-server`.** Three projects use it:
   - `YuanpingSong/ultracodex` runs Claude Code workflow scripts unmodified on Codex.
   - `scasella/claude-dynamic-workflows-codex` (330 stars) re-hosts the CC workflow DSL.
   - OpenAI's own `openai/codex-plugin-cc` (35k stars) "wraps the Codex app server".

   ultracodex and scasella map `agent()` to `thread/start` + `turn/start` with `outputSchema`. [verified-source] codex-plugin-cc has no `agent()` DSL; it runs review/rescue jobs over the app server, and was checked from its README only. (Narrowed in the adversarial pass.)
4. **The in-Codex, "feels like a mode" pattern is plugin + skill + goal.** `just-every/plugin-ultracode`:
   - is a Codex plugin whose skill shells out to a Node engine that fans out real `codex exec` children;
   - "Always use a Codex goal when Ultracode is invoked … so every continuation re-triggers this skill".

   `oh-my-codex` (33.7k stars) uses native Stop-hook `decision:"block"` continuation for its Ralph, autopilot and team loops. Its hook script is 23k lines. [verified-source]
5. **`codex mcp-server` is gone (removed in 0.154.0).**
   - MCP wrappers such as `kky42/codex-as-mcp` and `leonardsellem/codex-subagents-mcp` now have to spawn `codex exec` themselves.
   - OpenAI calls the app server "experimental and isn't supported for production workloads". [verified-source]
6. **MCP tool timeout: the docs say a 60 s default, but 0.167.1 uses 300 s.**
   - Source: `DEFAULT_TOOL_TIMEOUT = 300s`, `rmcp_client.rs:123`.
   - Experiment: a 90 s tool call completed by default. With `tool_timeout_sec=15` it failed with "timed out awaiting tools/call after 15s". The verifier then ran a 330 s call with no override, and it failed at the boundary with "timed out awaiting tools/call after 300s" (Verification V1).
   - The config parser puts no upper limit on `tool_timeout_sec` (`config/src/mcp_types.rs:686-710`). [verified-source]
   - Any synchronous MCP-hosted orchestration over 5 minutes needs `tool_timeout_sec` raised, or an async start/status/result design. [verified-source + verified-experiment]
7. **MCP servers run outside the Codex sandbox and do not inherit `CODEX_HOME` by default.**
   - A probe MCP server under `codex exec -s workspace-write` could write `$HOME` and got an empty `CODEX*` env.
   - The same script under `codex sandbox` could not write `$HOME` and saw `CODEX_HOME`. [verified-experiment]
   - The cause is an env whitelist. MCP stdio servers get only `HOME, LOGNAME, PATH, SHELL, USER, __CF_USER_TEXT_ENCODING, LANG, LC_ALL, TERM, TMPDIR, TZ`, plus whatever `env` / `env_vars` adds (`rmcp-client/src/utils.rs:16-40,163-175`). `-c 'mcp_servers.<id>.env_vars=["CODEX_HOME"]'` forwards it; this was confirmed live (Verification V2). [verified-source + verified-experiment]
8. **On Linux, nested Codex inside a Codex shell sandbox only partly works.**
   - A child `codex exec` can talk to the model, but only if the outer sandbox has network.
   - Any child tool call that builds its own sandbox fails with "app-server socket directory must be a user-owned directory with mode 0700". This reproduces #53799 on 0.167.1.
   - Only an inner `danger-full-access` child can run tools, and the outer sandbox still confines it.
   - ultracodex's auto-detection of nested sandboxes keys on `CODEX_SANDBOX=seatbelt`, which is macOS-only and absent on Linux. [verified-experiment + verified-source]
9. **By default, tool results are middle-truncated to about 10k tokens before the model sees them.**
   - A 940 KB MCP result was kept in history as head + "…223013 tokens truncated…" + tail.
   - The notice in the actual model request understates the cut: the same span showed "…8 tokens truncated…" there (Verification V3).
   - The global `tool_output_token_limit` raises the budget. With `-c tool_output_token_limit=200000`, a 6,000-row result reached the model with no gap. A per-tool `output_token_limit` can only lower it.
   - Orchestrators should still write full results to files and return pointers or summaries. [verified-experiment + verified-source]
10. **Anthropic describes dynamic workflows and ultracode as follows.**
    - Dynamic workflows: "A workflow moves the plan into code … so Claude's context holds only the final answer".
    - Ultracode: "a Claude Code setting that turns on automatic workflow orchestration for the session … Claude plans a workflow for each substantive task instead of waiting for you to ask".
    - These are the two behaviours codex-ultra must reproduce: script-owned control flow, and a standing opt-in trigger. [verified-source]
    - In CC 2.1.323, the ultracode setting does not change effort. Setting it adds an `ultra_effort_enter` reminder and auto-loads the `workflow-authoring` skill on the first prompt. This was observed live with `--effort low` (Verification V9). [verified-experiment + verified-source]

---

## 2. Detailed findings

### 2.1 Official guidance - OpenAI

**Responses API multi-agent guide** (https://developers.openai.com/api/docs/guides/responses-multi-agent, `web/api_docs_guides_responses-multi-agent.txt`)
- Lines 1008-1024 contain a decision table. "Use Multi-agent when … Work can be split into independent, bounded tasks / Separate context improves focus / Parallel exploration… / Comparing independent findings improves coverage". Its counterpart reads "Prefer one agent when … Each step depends directly on the previous step / … / Agents would contend over the same mutable resource / **You require a fixed, deterministic execution graph**". [verified-source]
- Scope: the whole guide covers the Responses API's hosted multi-agent (`multi_agent.enabled`, `client.beta.responses`). It is not Codex CLI documentation. [verified-source, live re-fetch 2026-11-13]
- Line 1191: "Multi-agent imposes no fixed limit on the total number of subagents or tree depth. For most tasks, use the default `max_concurrent_subagents` value of `3`." The limit counts active subagent turns across the whole tree. **This is a Responses API parameter.** Codex CLI does not have it; its own limits are in 2.5 P8. [verified-source]
- Line 2339: inter-agent `agent_message` "carries an encrypted message". Message content between agents is not inspectable by an outside orchestrator. [verified-source]

**Codex subagents doc** (https://learn.chatgpt.com/docs/agent-configuration/subagents, `web/subagents.txt`)
- Lines 976-986:
  - "With Ultra, ChatGPT can proactively delegate work when parallel agents would materially improve speed or quality." This applies to ChatGPT-hosted runs.
  - "Current local Codex releases delegate when you ask directly or when applicable `AGENTS.md` or skill instructions request it." [verified-source]
  - The 0.167.1 binary goes further than this doc. Reasoning effort `ultra` (`protocol/src/openai_models.rs:77,94`) selects `PROACTIVE_MULTI_AGENT_MODE_TEXT` ("Proactive multi-agent delegation is active…", `prompts/src/model_messages/multi_agent.rs:47`). Other efforts get the explicit-request-only text (line 46).
  - Live trace on Bedrock: `-c model_reasoning_effort=ultra` produced a request with `reasoning={'effort':'xhigh'}` and the proactive text. `high` produced the explicit-only text. So local Codex *can* delegate proactively, via the effort setting. [verified-source + verified-experiment, Verification V4]
- Line 1193: "In non-interactive flows, or whenever a run can't surface a fresh approval, an action that needs new approval fails and Codex surfaces the error back to the parent workflow." [verified-source]
- Lines 1196-1205:
  - "Subagents inherit the parent turn's current sandbox and approval settings … A custom agent file can't replace those settings."
  - "Custom agent instructions can ask an agent to avoid edits, but they don't create a separate read-only sandbox."
  - So native sub-agents cannot give each role its own sandbox. [verified-source]
- App-server schema: the `multiAgentMode` field on `ThreadStartParams` / `TurnStartParams` is described as "@deprecated Ignored. Use Ultra reasoning effort for proactive multi-agent behavior." Its enum is `explicitRequestOnly | proactive | {custom}` (generated schema, `work/appschema/v2`). [verified-experiment]

**MultiAgent V2 behaviour** (openai/codex#32705, "MultiAgentV2 is fundamentally broken as a forced runtime…", open)
- The model catalog forces V2.
- `hide_spawn_agent_metadata=true` removes `agent_type`, `model`, `reasoning_effort` and `service_tier` from `spawn_agent`.
- `fork_turns` defaults to all.

Per-call model and role routing through native `spawn_agent` is therefore unreliable. [verified-source] Sibling report 03 covers the V2 tool surface in depth.

**Hooks** (https://learn.chatgpt.com/docs/hooks, `web/hooks.txt`)
- Line 1176: "`command` and `mcp_tool` handlers are supported. `prompt` and `agent` handlers are parsed but skipped." [verified-source]
- Line 1289: "Hooks use an existing MCP connection. They don't start or reconnect servers." [verified-source]
- Line 1550: "Subagent hooks use the parent session id." [verified-source]
- Lines 2299-2303 (Stop): "`decision: "block"` doesn't reject the turn. Instead, it tells Codex to continue and automatically creates a new continuation prompt that acts as a new user prompt, using your `reason` as that prompt text." This is the official mechanism for Ralph-style loops. [verified-source]
- Live under `codex exec` (Verification V5):
  - A command Stop hook blocked once, and the model answered the `reason`.
  - The continuation ran inside the **same turn**: same `turn_id`, a single `turn.completed`.
  - The hook's second call had `stop_hook_active: true`.
  - A `prompt` hook was skipped with "prompt hooks are not supported yet". An `mcp_tool` Stop hook did call `tools/call` on a configured server.
  - The docs say "The shorter hook or server timeout applies" to `mcp_tool` hooks. [verified-experiment + verified-source]

**Goals.**
- App-server methods: `thread/goal/set|get|clear` (`web/app-server.body:303-305`). `ThreadGoalSetParams` has `{objective, origin, status, threadId, tokenBudget}` (generated schema). [verified-source + verified-experiment]
- Release notes (`web/releases.json`):
  - 0.133.0: goals enabled by default.
  - 0.151.0: nested subagent tokens count toward goal budgets.
  - 0.155.0: goals recover after a daemon restart. [verified-source]
  - 0.155.0 also has "#44320 Block goals after three empty automatic…". In source, `ext/goal/src/accounting.rs:238-245` blocks the goal once `consecutive_empty_turns >= 3`, and `ext/goal/src/extension.rs:425-440` stops it on a usage limit or a turn error. A goal-driven loop therefore stops itself if continuations do no work. [verified-source]
- Model-facing goal tools: `get_goal`, `create_goal`, `update_goal` (`ext/goal/src/spec.rs:9-11`). [verified-source]
- Live, one run (Verification V10): under `codex exec`, the model called `create_goal` and got `"status":"active"`. The run then ended after that single turn with rc 0. There was no automatic continuation turn, and the goal's work was never done. [verified-experiment; that this holds for every exec run is inferred]

**Code mode.** `features.code_mode.enabled`: "This feature is under development and off by default" (`web/config-file_config-reference.txt:1216-1217`). Sibling report 06 has the details. [verified-source]

**SDK and app-server.**
- `codex mcp-server` was removed:
  - Docs: "The `codex mcp-server` command and the standalone `codex-mcp-server` binary have been removed … Use the Codex app server" (https://learn.chatgpt.com/docs/mcp-server, `web/g_8dd981fe.txt:957-960`; `web/codex-sdk.txt:972`).
  - Release notes: 0.154.0 "The deprecated `codex mcp-server` entry point is no longer available. (#42993)". [verified-source]
- `g_8dd981fe.txt:966-970`: the app server "isn't an MCP server or a drop-in replacement for an MCP client … The app-server command is experimental and isn't supported for production workloads." [verified-source]
- `web/app-server.body`:
  - 838: "`outputSchema` applies only to the current turn".
  - 532: `dynamicTools` is experimental, and is persisted and restored on `thread/resume`.
  - 1232-1240: dynamic tool calls arrive as server requests (`item/tool/call`).
  - 328: "`process/spawn` - start an explicit process session outside Codex's sandbox (experimental…)".
  - 946: `turn/steer` takes no overrides. [verified-source]
- 0.167.1 exposes 180 client methods (generated schema, `ClientRequest.json`). The orchestration-relevant ones:
  - `thread/start|resume|fork`
  - `turn/start|steer|interrupt`
  - `thread/goal/*`
  - `thread/queue/*`
  - `thread/inject_items`
  - `process/spawn|writeStdin|kill`

  `TurnStartParams` includes `outputSchema`, `collaborationMode`, `effort`, `sandboxPolicy`, `permissions` and `additionalContext`. `ThreadStartParams` includes `dynamicTools`, `developerInstructions`, `baseInstructions`, `config`, `sandbox`, `approvalPolicy` and `ephemeral`. [verified-experiment]
- SDKs: TypeScript `@openai/codex-sdk` and Python `openai-codex`, documented at `web/codex-sdk.txt`. Sibling report 05 covers them. [verified-source]

**OpenAI's stance on workflows.**
- openai/codex#24721, "Proposal: User-Defined Codex Workflows", open since 2026-05-27:
  - OpenAI contributor etraut-openai: "Thanks for the idea. How is this different than a skill that references other skills? Have you tried implementing a "workflow" this way? If so, in what way does it fall short?"
  - Community reply (matssk): the distinction "is **ownership of control flow**". [verified-source]
- openai/codex#25446, "Declarative Dynamic Workflows foundation for Codex", open. It points to a prototype branch `ErenAri/codex dynamic-workflows-pr4`: a `codex-workflows` crate with TOML manifests and DAG phase waves. It is not merged. [verified-source]
- openai/codex#36973 reports conflicting delegation guidance sent to the model **within a single request**, from different prompt layers. It is not a docs-versus-prompt mismatch. (Wording corrected in the adversarial pass.) [verified-source]

### 2.2 Official guidance - Anthropic (user-facing descriptions)

Source: https://code.claude.com/docs/en/workflows.md (`web/cc/workflows.md`). Quotations are verbatim. [verified-source]

- Line 13: "A dynamic workflow is a JavaScript script that orchestrates many subagents at once. Claude writes the script for the task you describe, and a runtime executes it in the background while your session stays responsive."
- Lines 20-28, comparison table (the key rows):

  | | Subagents | Skills | Agent teams | Workflows |
  |---|---|---|---|---|
  | Who decides what runs next | Claude, turn by turn | Claude, following the prompt | The lead agent, turn by turn | The script |
  | Where intermediate results live | Claude's context window | Claude's context window | A shared task list | Script variables |
  | Scale | A few delegated tasks per turn | Same as subagents | A handful of long-running peers | Dozens to hundreds of agents per run |
  | Interruption | Restarts the turn | Restarts the turn | Teammates keep running | Resumable in the same session |

- Line 30: "A workflow moves the plan into code. With subagents, skills, and agent teams, Claude is the orchestrator … A workflow script holds the loop, the branching, and the intermediate results itself, so Claude's context holds only the final answer."
- Line 32: "it can have independent agents adversarially review each other's findings before they're reported, or draft a plan from several angles and weigh them against each other".
- Line 140: "Ultracode is a Claude Code setting that turns on automatic workflow orchestration for the session, at whichever effort level the session runs at. With it on, Claude plans a workflow for each substantive task instead of waiting for you to ask."
- Line 150: "A single request can turn into several workflows in a row: one to understand the code, one to make the change, and one to verify it … each request uses more tokens and takes longer than the same request without a workflow."
- Lines 247 and 279 are example prompts, not a documented runtime rule. They contain the stop conditions "keep fixing the reported errors until the type check passes or two rounds in a row make no progress" and "stop once two rounds in a row find nothing new".
- The docs also give documented runtime limits and behaviours (added in the adversarial pass; `web/cc/workflows.md`) [verified-source]:
  - Concurrency and size (lines 355-358):
    - 16 concurrent agents by default. `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` accepts 1-256 (v2.1.269+).
    - At most 4,096 items per `parallel()` / `pipeline()`.
    - At most 1,000 agents per run.
  - Retries (line 311): a schema-validated `agent()` gets 5 attempts (`MAX_STRUCTURED_OUTPUT_RETRIES`).
  - Script restrictions:
    - `Date.now()`, `Math.random()` and a no-argument `new Date()` throw, so a relaunched run replays the same `agent()` calls (line 324).
    - `import()` fails.
    - There is no mid-run user input (lines 352-354).
  - "Large workflow" warning (line 444): shown above 25 agents or 1.5M projected tokens. It is advisory only.
  - Triggering ultracode:
    - The per-prompt keyword `ultracode` works only in prompts the user types. It is not honoured in `-p` prompts (lines 129-136).
    - The `ultracode` setting leaves the effort level unchanged. Only the `--effort ultracode` flag / SDK `effortLevel:"ultracode"` also set `xhigh` (`model-config.md:671`). Before v2.1.284, turning ultracode on set `xhigh` (`model-config.md:679`).
  - With ultracode on (lines 152-157), these checks are lifted:
    - the Large-workflow warning is suppressed;
    - the session's concurrent-subagent limit is not enforced;
    - auto mode does not ask to approve the first workflow launch.

The community reverse-engineering in `TokenRollAI/claude-code-workflow-research` (TLDR.md, in Chinese) agrees on the mechanics [verified-source]:
- `Workflow` is a local tool, not a special API endpoint.
- The main model writes the script and the local runtime executes it.
- `agent(prompt, {schema})` forces the sub-agent to call `StructuredOutput`.
- Agents do not talk to each other; the JS passes results along.

Sibling reports 01 and 02 cover the runtime itself.

### 2.3 Prior-art catalog - Codex side

Summary table. Stars are from the GitHub search API on 2026-11-13. HEAD is the commit of the clone.

| Project | Mechanism | Who owns control flow | Maturity | Most reusable part |
|---|---|---|---|---|
| YuanpingSong/ultracodex | External TS engine over `codex app-server` JSON-RPC | Script (CC workflow DSL) | 65 stars, HEAD ac349f8 2026-09-07, MIT; has a protocol conformance audit | thread/turn mapping; schema repair loop; turn/interrupt grace; loop-engineering map |
| scasella/claude-dynamic-workflows-codex | CC skill/plugin + external runtime over the local app-server (node:vm) | Script (CC DSL, authored by Claude) | 330 stars, HEAD 16524be 2026-07-11, MIT; "verified vs codex 0.144.0" | DSL → app-server mapping table; strict-schema normalization; journal resume; human() gates |
| openai/codex-plugin-cc | CC plugin wrapping the Codex app server | Claude Code; Codex as reviewer/rescuer | 35,090 stars, Apache-2.0, official OpenAI | Stop-hook review gate; background job + status/result/cancel |
| just-every/plugin-ultracode | Codex plugin + skill → Node engine → `codex exec` children (or app-server) | Engine script; parent Codex synthesises | 48 stars, v0.3.0, HEAD 9dde008 2026-07-10; plugin.json says MIT, no LICENSE file | Goal-prefix trick for standing mode; read-only workers by default; worktree isolation |
| PabloNAX/ultracode-skill | Skill only, over native spawn_agent | Model, following the skill | 196 stars, HEAD bfa2d92 2026-06-15, MIT | Mode taxonomy (Direct/Workflow/Delegated) |
| yehyakin/codex-prove | Skill only, native subagents with model tiers | Model | 243 stars, v1.2.0, HEAD c54a592 2026-10-02, MIT | Tiered model routing |
| rafaelob/fleet-codex | MAv2 custom-agent TOMLs + skills | Model (lead agent) | 14 stars, 0.6.0 "community preview", MIT | Native child wait guidance |
| mrweixy/task-orchestrator | Skill + local Python kernel (TaskGraph scheduler) | Kernel decides readiness; model executes | 7 stars, v0.1.7, MIT | Controller ledger; Finding Manifest |
| LEO001020/codex-loop-orchestra | Desktop root + supervised WSL `codex exec` workers | External supervisor | 10 stars, HEAD 03ee8cc 2026-09-11 | Slot refill; DAG gate; append-only typed events |
| Yeachan-Heo/oh-my-codex | Plugin + skills + native Stop/SubagentStop hooks + tmux teams | Hooks (state machine) + model | 33,774 stars, v0.22.6, HEAD 610be90 2026-11-10 | Stop-hook continuation; thread-limit blocker handling; staged skills |
| kky42/codex-as-mcp | FastMCP server spawning `codex e` | Calling agent | 177 stars, HEAD 4642dff 2026-06-29, no LICENSE file | Timeout warning; parallel spawn tool |
| leonardsellem/codex-subagents-mcp | MCP `delegate` tool → `codex exec --profile` | Calling agent | 161 stars, HEAD cae1536 2025-12-29, MIT | Persona via temp workdir + AGENTS.md |
| Suraj1235/open-dynamic-workflows | Daemon (QuickJS-WASM) + MCP + skills; `integrate codex` | Script | 50 stars, HEAD 972bb98 2026-07-09, MIT | Async odw_run/status/result MCP shape |
| OnlyTerp/UltraCode-Shim | Loopback API proxy | n/a (API-level shim) | 444 stars, HEAD 1870e58 2026-07-30, MIT | Its finding that "UltraCode" at the API level is mostly a prompt + effort setting |

#### A. External runtime over the app-server (strongest deterministic prior art)

**YuanpingSong/ultracodex** - "Run Claude Code workflow scripts, unmodified, on the OpenAI Codex CLI" (`repos/YuanpingSong_ultracodex`).

Mechanism [verified-source]:
- `codex.ts` calls `thread/start` with `{cwd, approvalPolicy:"never", sandbox, ephemeral:false}` and a 30 s RPC timeout.
- Each agent turn is a `turn/start` with `outputSchema`. If the wire rejects the schema, it retries without it.
- It then validates engine-side and runs up to `schemaRetries` repair turns on the same thread. On final failure it returns null.
- Network is turned on with `-c sandbox_workspace_write.network_access=true`.
- `turn.ts` consumes `turn/started`, `item/started`, `item/completed` and `turn/completed`, and implements `turn/interrupt` with a grace timer.
- `client.ts` refuses all server-initiated requests.

Lessons [verified-source]:
- `docs/operations.md:160-173`:
  - Nested fleets need a writable `CODEX_HOME` with a copied `auth.json`.
  - "Inner agents cannot build their own sandboxes (macOS rejects nested Seatbelt) - the engine detects this automatically (codex sets CODEX_SANDBOX=seatbelt) and runs inner agents without their own sandbox … this erases per-profile granularity."
  - Schema repair is 3 turns, then null.
  - `codex resume <threadId>` works for any agent.
- Conformance audit dated 2026-09-07:
  - Protocol growth from 0.144 to 0.153.4 was additive.
  - Method: `codex app-server generate-json-schema --experimental --out <dir>`.
  - The audit flags that the approval reply `{decision:"denied"}` is invalid in 0.153.4, whose enums are allow/cancel/decline/deny.
- `loop-engineering-community-map.md`:
  - Lifecycle: Trigger / Discover / Delegate / Act / Verify / Persist / Decide.
  - Stop conditions: goal met, budget, stalled, needs human.
  - "Maker self-grading is treated as unreliable".
  - Gaps it names: a deterministic `check()` primitive, anti-cheat, stall detection.
  - "no dedicated loop primitive … Loops are normal JavaScript".

Linux caveat [verified-experiment, E-nest2]: the `CODEX_SANDBOX` auto-detection does not fire on Linux, because there is no such variable inside a bwrap sandbox.

**scasella/claude-dynamic-workflows-codex** - a CC skill/plugin `/codex-workflows`. Claude authors a workflow script, and it runs on the local Codex app-server (`repos/scasella_claude-dynamic-workflows-codex/README.md`). [verified-source]
- README:541: "Claude Code's workflow runtime is sealed inside its binary, so this is an **external re-host** of the DSL. The only provider-specific piece is `agent()`".
- Mapping table (README):

  | CC DSL | app-server equivalent |
  |---|---|
  | `agent(prompt)` | `thread/start` + `turn/start`, taking the last `agentMessage.text` |
  | `schema` | "native `turn/start.outputSchema` (auto-normalized for strict mode)" |
  | `agent.start` | a session |
  | `session.steer` | another `turn/start` on the same thread |
  | `--resume` | `thread/resume` |
  | `agentType` | `.claude/agents/x.md` → `developerInstructions` |
  | models | Opus → Sol, Sonnet → Terra, Haiku → Luna, via `model/list` |
  | permissions | `approvalPolicy:"never"` + sandbox |

- Extras:
  - `human()` gates with a default timeout
  - journal resume
  - `--multi` fleet supervision
  - `@@ASK` escalation
  - scripts run in `node:vm`

**openai/codex-plugin-cc** - OpenAI's official plugin that lets Claude Code use Codex (`gh/codex-plugin-cc.README.md`). [verified-source]
- Commands: `/codex:review`, `/codex:adversarial-review`, `/codex:rescue`, `/codex:status`, `/codex:result`, `/codex:cancel`, with `--background`.
- "The Codex plugin wraps the Codex app server."
- Review gate: "uses a `Stop` hook to run a targeted Codex review … If that review finds issues, the stop is blocked". It warns that this "can create a long-running Claude/Codex loop and may drain usage limits quickly".
- Relevance: OpenAI's own integration picked the app-server, not exec or MCP. Async background jobs with status/result polling avoid tool timeouts. [inferred]

Also seen, but not inspected (search description only) [verified-source: description only]:
- KingGyuSuh/ultracodex (13 stars): "Blend Codex headless into Claude Code's Workflow (ultracode) orchestration".
- alexzh3/codex-orchestrator (92 stars): a CC plugin that orchestrates Codex agents.
- kingbootoshi/codex-orchestrator (361 stars): delegates to Codex via tmux sessions.

#### B. In-Codex plugin + skill that spawns `codex exec` children

**just-every/plugin-ultracode** (`repos/just-every_plugin-ultracode`). [verified-source]
- Package: a Codex plugin (`.codex-plugin/plugin.json` with `"skills": "./skills/"`). The skill `skills/ultracode/SKILL.md` is 17,870 bytes.
- What it does (AGENTS.md:9): "fans out real `codex exec` subprocesses for deep code investigation, planning, and review, then returns structured results to the parent Codex thread where the final synthesis and edits happen."
- Transport: `exec` or `app-server`.
- Standing-mode trick (SKILL.md:117): "**Always use a Codex goal when Ultracode is invoked**, prefixing the objective with `Use $ultracode to ...` so every continuation re-triggers this skill."
  - Two limits on the trick, added in the adversarial pass. Since 0.155.0 (#44320), a goal is blocked after 3 consecutive empty automatic continuation turns.
  - In a single `codex exec` run, an active goal produced no continuation turn at all (Verification V10). The trick therefore depends on a host that drives goal continuations, such as the TUI or an app-server session. [verified-source + verified-experiment; the host dependence is inferred]
- Workers:
  - read-only by default
  - writable workers get worktree isolation
  - default worker timeout is 20 min, with no retry
- `buildCodexArgs`: `exec --json [--ephemeral] --skip-git-repo-check --sandbox <s> -c approval_policy="never" [--output-schema] --output-last-message <f> --cd <cwd> [-m] [-c model_reasoning_effort] [-p] [--add-dir] -`.
- Outdated claim: `scripts/ultracode-engine.js:798` says "Resume turns cannot pass --output-schema (the CLI rejects it)". In 0.167.1, `codex exec resume` **accepts** `--output-schema` and it **constrains the resumed turn**: a resumed thread asked for prose returned `{"color":"blue","count":7}`, matching the schema (Verification V6). It rejects `-s` and `-C`. [verified-experiment, E-resume + V6]

**LEO001020/codex-loop-orchestra** - a Desktop root agent plus supervised WSL `codex exec` workers. [verified-source]
- Claims: 100+ concurrent agents, slot refill, a DAG gate, worktrees, typed append-only events, and independent audit models.
- Maturity: low (10 stars).

#### C. Skill-only patterns over native `spawn_agent`

The model owns control flow in all of these, so none is deterministic. [inferred]

- **PabloNAX/ultracode-skill**: `ultracode/SKILL.md`, `agents/openai.yaml` and references. [verified-source]
  - Modes: Direct / Workflow / Delegated.
  - Uses native `spawn_agent`; "Keep integration in the parent session".
  - Cross-host: Codex, CC, Antigravity.
- **yehyakin/codex-prove**: Sol controls; Astra takes hard problems and read-only review; Luna runs batch work. Modes: Direct / Solo / Assist / Coordinated. [verified-source]
- **rafaelob/fleet-codex**: MAv2 lead + specialist TOML arrangements, cap 6. It recommends a "one-minute minimum and five-minute default for native child waits". [verified-source]
- **mrweixy/task-orchestrator**: a skill plus a local Python kernel that schedules a TaskGraph deterministically, with a controller ledger and a Finding Manifest. This is the closest to determinism without an external runtime: the kernel decides what is ready, the model executes. [verified-source]

#### D. Hook-driven continuation - oh-my-codex

**Yeachan-Heo/oh-my-codex** (v0.22.6, 33.7k stars). [verified-source]
- Skill pipeline: `$deep-interview` → `$ralplan` → `$ultragoal`, plus `$team` (tmux + worktrees) and `$autopilot`.
- A native Stop hook returns `decision: "block"` to continue Ralph, autopilot, ultrawork, ultraqa and team phases. `src/scripts/codex-native-hook.ts` has 27 block sites. The line numbers originally cited here were imprecise; corrected values from the adversarial pass:
  - 2042 is a `sloppy_fallback_diff_audit` block.
  - 2980 and 3072 are team-worker blocks.
  - Mode/phase continuation is at about 3246/3258.
  - `ralph_completion_audit` is at about 21669.

  SubagentStop records child completion.
- It parses the native error "agent thread limit reached" and records it as a blocker (`src/leader/__tests__/contract.test.ts:307,359`).
- Ships as a plugin at `plugins/oh-my-codex`, with durable guidance in AGENTS.md.
- Cost of the approach: `codex-native-hook.ts` is 23,317 lines. Hook-driven state machines get large. [verified-source; the size judgement is inferred]

#### E. MCP wrappers over `codex exec`

- **kky42/codex-as-mcp**: a FastMCP server with `spawn_agent` and `spawn_agents_parallel`. [verified-source]
  - Runs `codex e --cd {cwd} --skip-git-repo-check --dangerously-bypass-approvals-and-sandbox --output-last-message {tmp} -`, with `DEFAULT_TIMEOUT_SECONDS` set to 8 h.
  - README:117-155 has a section "`spawn_agent` times out after ~60s" that quotes "timed out awaiting tools/call after 60s" and advises `tool_timeout_sec = 600`.
  - The older default was 60 s; 0.167.1 uses 300 s (see 2.5 P1).
- **leonardsellem/codex-subagents-mcp**: a single `delegate` tool. It builds a temp workdir with an AGENTS.md persona and runs `codex exec --profile <agent>`. README:121: "Note: MCP servers run outside Codex's sandbox." [verified-source] This was confirmed in E-mcp-sandbox.

#### F. Script engines with their own sandbox

- **Suraj1235/open-dynamic-workflows**: a daemon engine in a QuickJS-WASM sandbox. [verified-source]
  - `odw-daemon integrate codex` installs a Codex plugin, an MCP server (`odw_plan`, `odw_run`, `odw_status`, `odw_result`, `odw_control`) and skills.
  - Codex compatibility row: "No - Codex exposes plugins, MCP/tools, and skills, but no documented extension API to invoke the host model directly; full ODW uses the daemon".
  - It notes that OpenAI closed the MCP sampling PR. I confirmed openai/codex#5116 "Add MCP Sampling Support to Enable Agentic MCP Tools" was closed on 2025-10-17.
  - 0.167.1's rmcp client has an elicitation handler (`create_elicitation`) but no sampling handler. [verified-source]
- **QuintinShaw/pi-dynamic-workflows** (594 stars, HEAD 28dcbf7 2026-11-12, MIT): CC-style workflows for the Pi harness. [verified-source]
  - Trigger: a keyword.
  - Journaled resume reuses the "longest unchanged prefix", with `resumeMode: replay-completed`.
  - `checkpoint()` gates and a `workflow_control` tool.
  - The resume design can be reused directly.

#### G. Proxy shim

**OnlyTerp/UltraCode-Shim** - a loopback proxy that gives other models CC's ultracode. Its key finding (README:38-39): "At the API level, 'UltraCode' is just effort=xhigh + adaptive thinking + a big max_tokens + one system reminder". [verified-source: this is the shim author's claim]

This is outdated for current CC. Corrected in the adversarial pass:
- It describes pre-v2.1.284 behaviour, and the `--effort ultracode` launch route, which do set `xhigh` (`model-config.md:671,679`).
- In CC 2.1.323, the `ultracode` setting keeps the session's effort. Live with `--settings '{"ultracode":true}' --effort low`, the session got an `ultra_effort_enter` (full) reminder **and** an auto-loaded `workflow-authoring` skill (about 18 KB) on the first prompt (Verification V9). [verified-experiment]

So the trigger side is a standing instruction plus an auto-loaded authoring reference, and the orchestration lives in the client runtime. [inferred]

### 2.4 Prior-art catalog - Ralph loops and cross-provider review (Claude Code side and multi-backend)

- **anthropics/claude-plugins-official `plugins/ralph-loop`**: a Stop hook blocks exit and re-feeds the same prompt. Usage: `/ralph-loop "<prompt>" --max-iterations <n> --completion-promise "<text>"`. Codex has the equivalent Stop `decision:"block"` semantics (2.1). [verified-source]
- **mikeyobrien/ralph-orchestrator** (3,203 stars, Rust): hat-based roles and multiple backends, including Codex. [verified-source]
  - Backpressure gates.
  - Stops on `LOOP_COMPLETE` or the iteration limit.
  - `human.interact` via Telegram.
- **umputun/ralphex** (1,515 stars, Go): a fresh session per plan task. [verified-source]
  - Multi-phase review: 5 agents → codex → 2 agents.
  - A `--codex` executor mode.
- **chaseai-yt/claudex-loop** (3,404 stars): a CC skill for four-phase plan hardening (recon, interrogate, Codex adversarial review, cross-model build/inspect). Principle: "Whoever built it never grades it." [verified-source]
- Claude-side orchestration frameworks seen in search (descriptions only, not inspected) [verified-source: description only]:
  - Yeachan-Heo/oh-my-claudecode (40,795 stars), "Teams-first Multi-agent orchestration for Claude Code". It is the sibling of oh-my-codex.
  - barkain/claude-code-workflow-orchestration (89 stars).
  - AGI-is-going-to-arrive/workflow-cookbook (147 stars), a cookbook of CC dynamic-workflow recipes.

### 2.5 Known pitfalls (with reproductions)

**P1 - MCP tool timeouts. The docs and the code disagree.**
- Docs:
  - `extend_mcp.txt:1222-1224`: `startup_timeout_sec` "Default: `10`", `tool_timeout_sec` "Default: `60`".
  - config-reference: "Override the default 60s per-tool timeout". [verified-source]
- Source (0.167.1): `codex-mcp/src/rmcp_client.rs:122-123` sets `DEFAULT_STARTUP_TIMEOUT = 30s` and `DEFAULT_TOOL_TIMEOUT = 300s`. These are applied in `connection_manager.rs:525-529`. [verified-source]
- Experiment:
  - A `slow_sleep(90)` tool completed with "DONE after 90.0 s" and no override.
  - With `tool_timeout_sec=15`, `slow_sleep(40)` failed with "timed out awaiting tools/call after 15s". [verified-experiment, E-mcp-timeout]
  - Adversarial pass: `wait(330)` with no override failed with "timed out awaiting tools/call after 300s". The server log shows the call arriving at 1794528705.9, and the run ended at 1794529009, about 303 s after the call started (307 s after launch). The 300 s default is the effective boundary. [verified-experiment, Verification V1]
- No ceiling: `option_duration_secs` in `config/src/mcp_types.rs:686-710` parses any non-negative value and does not cap it. [verified-source]
- The ~60 s errors reported by codex-as-mcp users come from older versions. [inferred]
- Release 0.166.0 (2026-10-29) includes "#57196 Isolate MCP inputs and timeouts for callers sharing a connection". [verified-source]

**P2 - Result truncation.**
- Tool outputs stored in history are truncated by `truncation_policy`. `models-manager/models.json` gives all 12 models `{"mode":"tokens", "limit":10000}`. [verified-source]
- Tuning:
  - Globally with `tool_output_token_limit`. The quoted description, "Token budget for storing individual tool/function outputs in history", is from the docs (`config-reference.txt:1701`). The source doc comment at `config_toml.rs:345` reads "Token budget applied when storing tool/function outputs in the context manager".
  - `models-manager/src/model_info.rs:32-44` replaces the model's `truncation_policy` with this limit, so it can **raise** the budget.
  - Per tool with `mcp_servers.<id>.tools.<tool>.output_token_limit`. That value is min'd with the global budget (`core/src/mcp_tool_call/conversation_history.rs:152-155`), so it can only **lower** it. [verified-source]
- Experiment:
  - A 940,013-byte MCP result was recorded whole in the event stream (`mcp_tool_call` result 960,085 bytes JSON).
  - The history record (`payloads/9.json`, a `response_item`) held head + tail: "line 000510 …223013 tokens truncated…ine 019490".
  - The model saw line 019999 and the end marker. [verified-experiment, E-big-output]
- **Corrected in the adversarial pass: the model did not misquote the notice.**
  - The actual model request (`payloads/10.json`, keys `model`/`input`/…) contains "line 000510 …8 tokens truncated…ine 019490" over the same span. The model quoted that accurately.
  - The verifier's rerun showed the same pattern: "…66013 tokens truncated…" in the history record versus "…7 tokens truncated…" in the request. The model-visible notice therefore under-reports how much was cut.
  - Likely cause: the stored output is truncated a second time when the request is built, and the notice then reports only that second cut. [verified-experiment, Verification V3; the cause is inferred]
- Raising the global budget works: with `-c tool_output_token_limit=200000`, the model reported highest row 005999, TAIL-MARK visible, and no gap. The default run reported a gap resuming at row 005539. [verified-experiment, Verification V3]
- Native sub-agent results are the child's last assistant message, and errors are cut to about 900 tokens (sibling report 03, §2.5 "How results return to the parent; wait semantics"). [verified-source, cross-ref]
- The CC analogue: workflow `<result>` is truncated at 8000 chars and points to an output file (sibling report 01). [verified-source, cross-ref]

**P3 - Nested Codex sandbox on Linux.**
- Issues:
  - openai/codex#53799 "Nested Linux Codex sandbox fails before command execution: masked daemon directory (000) conflicts with inner 0700 check", reproduced by others on 0.162.1 and 0.163.0.
  - #51964, a nested bwrap registry lock on 0.153.4. [verified-source]
- Reproduction on 0.167.1 x86_64 WSL2 [verified-experiment, E-nest1 to E-nest7]:
  - `codex sandbox -P :read-only -- /bin/true` → rc 0.
  - `codex sandbox -P :workspace -- codex sandbox -P :read-only -- /bin/true` → "error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700", rc 1.
  - A nested `codex exec` under `-P :workspace` cannot load AWS credentials, because the network is disabled (`CODEX_SANDBOX_NETWORK_DISABLED=1`).
  - With workspace-write + `network_access=true`, the nested `codex exec` answered "PONG" (rc 0).
  - The nested child with `-s workspace-write` running `echo INNER_OK`: the command failed with the 0700 error.
  - The nested child with `-s danger-full-access` ran the shell. `touch ~/.aws/…` still failed with "Read-only file system", so the outer sandbox still applies.
- Inside the outer workspace-write sandbox, `~/.aws` is read-only, `/tmp` is writable, and the network works when enabled (E-probe-paths). The read-only `~/.aws` is a likely failure point for SSO token refresh in nested children. [inferred]

**P4 - MCP servers are unsandboxed and do not inherit the Codex env.**
- The same probe script was run two ways. [verified-experiment, E-mcp-sandbox]
  - Under `codex sandbox` (workspace-write): env `{CODEX_HOME}`, `NoNewPrivs 1`, `Seccomp_filters 2`, writing `$HOME` fails.
  - As an MCP server of `codex exec -s workspace-write`: env `{}`, `NoNewPrivs 0`, `Seccomp_filters 1` (same as the baseline shell), writing `$HOME` works.
- The cause is an env whitelist (`rmcp-client/src/utils.rs:16-40,163-175`). Extra variables are forwarded with `env` (literal values) or `env_vars` (names copied from the parent). Live: with `-c 'mcp_servers.v.env_vars=["CODEX_HOME"]'` the probe saw `{"CODEX_HOME": "/tmp/cxu-scratch-verify07/codexhome"}` and was still unsandboxed (`NoNewPrivs 0`, home-write OK). [verified-source + verified-experiment, Verification V2]
- So an MCP-hosted orchestrator can probably spawn sandboxed `codex exec` children without hitting P3; that was not run end to end. It must be given `CODEX_HOME` and credentials explicitly (`env_vars` is the mechanism), and it carries full user privileges. [inferred from the experiment]

**P5 - `codex exec resume` flag surface.**
- In 0.167.1:
  - `resume -s read-only` → "error: unexpected argument '-s' found".
  - `-C /tmp` → "unexpected argument '-C' found".
  - `--output-schema /dev/null` is parsed and fails only with "Output schema file /dev/null is not valid JSON". [verified-experiment, E-resume]
- `resume --help` lists `--output-schema`, `--json`, `-o`, `-m`, `-c`, `--ephemeral` and `--skip-git-repo-check`, but not `-s`, `-C`, `--add-dir` or `-p`. The adversarial pass found that it also lists `--dangerously-bypass-approvals-and-sandbox`, `--worktree` and `--ignore-user-config`.
- `--output-schema` on resume constrains the resumed turn's output (Verification V6). [verified-experiment]
- Sandbox and cwd are therefore fixed by the original session, or have to be set with `-c` overrides. [inferred]

**P6 - Strict structured output.**
- Codex sends `output_schema` with `strict: true` for user sessions. The flag is `!is_basic_session_source(...)` (`core/src/session/turn.rs:1782-1785`), and that function is true only for the guardian reviewer (`ext/guardian-reviewer/src/session.rs:10-16`). See also `codex-api/src/common.rs:395-412`. [verified-source]
- On the OpenAI provider, ultracodex and scasella both have to normalize schemas for strict mode, or retry without the schema. [verified-source]
- On amazon-bedrock-runtime a loose schema (not every property required, no `additionalProperties:false`) was accepted and honoured: `{"verdict":"pass","notes":"2+2=4."}`. The verifier reproduced this with a different loose schema: `{"verdict":"pass","notes":"3+3=6."}`. [verified-experiment, E-schema + Verification V7]
- Behaviour may differ by provider. Normalize anyway. [inferred]

**P7 - Approvals in headless runs.**
- Actions that need a fresh approval fail and surface the error to the parent (subagents.txt:1193). [verified-source]
- All app-server orchestrators set `approvalPolicy:"never"` and refuse server requests.
- ultracodex's audit found an invalid approval enum (`denied`) in older client code.
- Approval-reply enums change between versions. [verified-source]

**P8 - Native multi-agent limits.** (Corrected in the adversarial pass. The original "`max_concurrent_subagents` defaults to 3" is the Responses API parameter, not Codex CLI.)
- The Codex CLI setting is `agents.max_concurrent_threads_per_session`, alias `agents.max_threads` (`config/src/config_toml.rs:765-780`, `key_aliases.rs:22`). Defaults in `core/src/config/mod.rs:260-270`:
  - V1: `DEFAULT_AGENT_MAX_THREADS = Some(6)`.
  - V2: `DEFAULT_MULTI_AGENT_V2_MAX_CONCURRENT_THREADS_PER_SESSION = 4`. This count includes the root, so the effective limit is 4 − 1 = **3 spawned threads** (`mod.rs:1716-1730`). A configured `agents.max_threads` is mapped to V2 as value + 1 (`mod.rs:2872-2886`).
  - `DEFAULT_AGENT_MAX_DEPTH = 1`.
- "agent thread limit reached" (`protocol/src/error.rs:134`) occurs in practice; oh-my-codex handles it.
- V2 hides model and role arguments (#32705). `hide_spawn_agent_metadata` is true in 0.167.1 (`mod.rs:1426`).
- `wait_agent` `timeout_ms` is clamped (`core/src/tools/handlers/multi_agents/wait.rs:95-102`). The V2 range is 10 s minimum, 30 s default, 3600 s maximum (`mod.rs:262-264`).
- fleet-codex recommends 1-5 minute waits. [verified-source]

**P9 - Hook limits.**
- Only `command` and `mcp_tool` handlers run.
- Hooks do not start MCP servers.
- Sub-agent hooks share the parent session id.
- A Stop-hook loop with no budget can "drain usage limits quickly" (codex-plugin-cc). [verified-source]

**P10 - Protocol churn.**
- The app-server is experimental.
- scasella was verified against 0.144.0. ultracodex audited 0.144 to 0.153.4 and found additive changes.
- 0.167.1 generates 47 top-level and 423 v2 schema files. [verified-source + verified-experiment]
- Pinning a version and generating the schema per release is the practice in use (ultracodex). [verified-source]

---

## 3. Claim tags (load-bearing claims)

| # | Claim | Tag | Evidence |
|---|---|---|---|
| C1 | OpenAI's Responses API multi-agent guide (not Codex CLI) says to prefer one agent when "You require a fixed, deterministic execution graph" | verified-source (scope corrected) | responses-multi-agent.txt:1008-1024 |
| C2 | The docs say local Codex delegates only when asked or when AGENTS.md/skills instruct. **Corrected:** in 0.167.1, `model_reasoning_effort=ultra` turns on proactive delegation (wire effort `xhigh`) | verified-source (docs) + verified-experiment (binary differs) | subagents.txt:982-984; multi_agent.rs:46-47; Verification V4 |
| C3 | Custom agents cannot get their own sandbox; they inherit the parent's | verified-source | subagents.txt:1196-1205 |
| C4 | `multiAgentMode` is deprecated and ignored ("Use Ultra reasoning effort") | verified-experiment | generated schema 0.167.1 |
| C5 | OpenAI's reply to #24721 is "skill that references other skills?" | verified-source | GitHub issue #24721 |
| C6 | Stop `decision:"block"` creates a continuation prompt from `reason` (it continues within the same turn) | verified-source + verified-experiment | hooks.txt:2301-2303; Verification V5 |
| C7 | Hooks support only command/mcp_tool handlers and don't start MCP servers | verified-source + verified-experiment (handler types) | hooks.txt:1176, 1289; discovery.rs:782-795; Verification V5 |
| C8 | `codex mcp-server` was removed in 0.154.0; the app server is experimental, not for production | verified-source | release notes; g_8dd981fe.txt:957-970 |
| C9 | The app server exposes thread/turn/goal/process/spawn methods and `outputSchema` per turn | verified-experiment + verified-source | ClientRequest.json; app-server.body:838 |
| C10 | ultracodex, scasella and codex-plugin-cc all drive the app-server | verified-source | repo READMEs and code |
| C11 | just-every uses a goal prefix to keep re-triggering its skill | verified-source | SKILL.md:117 |
| C12 | oh-my-codex uses Stop-hook block continuation; the hook script is 23,317 lines | verified-source | codex-native-hook.ts |
| C13 | The MCP default tool timeout is 300 s in 0.167.1 (the docs say 60 s) | verified-source + verified-experiment | rmcp_client.rs:123; E-mcp-timeout; 330 s call failed at 300 s (Verification V1) |
| C14 | `tool_timeout_sec` is enforced | verified-experiment | E-mcp-timeout (15 s) |
| C15 | MCP servers run unsandboxed and get no CODEX_* env by default (env whitelist; `env_vars` forwards named variables) | verified-experiment + verified-source | E-mcp-sandbox; utils.rs:16-40; Verification V2 |
| C16 | Nested `codex sandbox` fails with the 0700 socket-dir error on Linux 0.167.1 | verified-experiment | E-nest3, E-nest6 |
| C17 | Nested `codex exec` can reach the model only if the outer sandbox has network | verified-experiment | E-nest4 (fail), E-nest5 (PONG) |
| C18 | ultracodex's nested-sandbox detection is macOS-only | verified-source + verified-experiment | operations.md:166; E-nest2 |
| C19 | Tool output is middle-truncated to about 10k tokens by default. The model-visible notice under-reports the cut, and the global `tool_output_token_limit` can raise the budget | verified-experiment + verified-source | E-big-output; models.json; model_info.rs:32-44; Verification V3 |
| C20 | `exec resume` accepts `--output-schema` (and it constrains output) but not `-s`/`-C` | verified-experiment | E-resume; Verification V6 |
| C21 | Bedrock accepted a non-strict output schema | verified-experiment | E-schema |
| C22 | Codex sends output schemas with strict:true | verified-source | turn.rs:1783; common.rs:405-407 |
| C23 | No MCP sampling support; sampling PR #5116 closed | verified-source | rmcp-client source; GitHub PR |
| C24 | The ~60 s timeout reports are from older Codex versions | inferred | codex-as-mcp README vs current source |
| C25 | The external app-server runtime is the most proven route to deterministic control | inferred | C1, C5, C10 |
| C26 | UltraCode at the API level is effort + one system reminder. **Corrected:** that is pre-v2.1.284 behaviour or the `--effort ultracode` flag. In CC 2.1.323 the setting keeps the effort and adds a reminder plus an auto-loaded workflow-authoring skill | verified-source (shim claim) + verified-experiment (current CC differs) | UltraCode-Shim README:38-39; model-config.md:671,679; Verification V9 |

---

## 4. Implications for codex-ultra

These are inputs to design, not a design.

1. **Control flow has to live in code outside the model.** OpenAI's Responses API guidance (C1, by analogy) and its reply on #24721 (C5) point away from native `spawn_agent` plus a skill as the source of determinism. Native proactive delegation does exist via `ultra` effort (C2), but it is still model-driven. The proven substrate is a script runtime driving `codex app-server`:
   - `thread/start` per agent
   - `turn/start` with `outputSchema`
   - `thread/resume` for repair and continuation
   - `turn/interrupt` for budgets

   ultracodex and scasella are working templates. [inferred from C1, C5, C9, C10]
2. **"Feels like a mode" comes from the trigger, not the engine.** There are three known trigger mechanisms:
   - a skill/plugin entry point (just-every, PabloNAX)
   - a goal whose objective re-invokes the skill on every continuation (just-every)
   - a Stop hook that blocks completion until the orchestrator reports done (oh-my-codex, ralph-loop, codex-plugin-cc)

   CC 2.1.323's own trigger is a standing reminder plus an auto-loaded authoring skill, independent of effort (C26 as corrected). Codex's nearest native analogue, `ultra` effort, only sets a proactive-delegation hint (C2).
   - A goal-based trigger is bounded by the 3-empty-turn guard.
   - It did not continue in a single `codex exec` run (V10). [inferred from C2, C6, C11, C12, C26]
3. **Avoid long synchronous MCP calls.** If the orchestrator is exposed as an MCP tool, prefer:
   - an async shape (start/status/result/cancel, as in open-dynamic-workflows and codex-plugin-cc)
   - or a raised per-server `tool_timeout_sec`

   The default 300 s will cut off real workflows; a 330 s call was cut off live (V1). The parser imposes no ceiling on `tool_timeout_sec`. [inferred from C13, C14]
4. **Where the orchestrator process runs decides whether children can be sandboxed on Linux.**
   - Launched from a Codex shell tool, it sits inside bwrap. Children's own sandboxes then fail (C16) and the model is reachable only with network on (C17).
   - Launched as an MCP server (C15), via app-server `process/spawn` (documented as outside the sandbox, experimental), or as a separately started process, children can keep per-role sandboxes.
   - An MCP-hosted orchestrator must be passed `CODEX_HOME`, provider and credential env explicitly. Use `mcp_servers.<id>.env_vars` for this (C15, V2). [inferred]
5. **Persist results to files and pass pointers.** Tool outputs and sub-agent results are truncated (C19; report 03). The orchestrator should:
   - write full per-agent outputs and journals to disk;
   - return only short summaries plus paths to the parent session.

   CC's workflow runtime does the same with its 8000-char result cap and output file.
   - The global `tool_output_token_limit` can raise the 10k budget, at a context cost.
   - Do not trust the model-visible truncation count; it under-reports the cut (V3). [inferred]
6. **Structured-output hygiene.**
   - Normalize schemas for strict mode: every property required, `additionalProperties:false`, nullable for optional fields.
   - Validate engine-side.
   - Run bounded repair turns on the same thread (ultracodex uses 3).

   Bedrock accepts loose schemas but OpenAI-hosted runs reportedly do not. [inferred from C21, C22, ultracodex/scasella]
7. **Quality patterns worth reusing:**
   - maker never grades its own work (claudex-loop, ultracodex map)
   - an independent adversarial reviewer per finding (CC docs line 32)
   - "two rounds in a row with no progress" as a stall stop (CC docs 247/279; these are example prompts, not a runtime rule)
   - a deterministic `check()` (tests, type-check) as the primary gate, with model judgment second
   - a budget stop via goal `tokenBudget` or engine counters
   - journaled resume by longest unchanged prefix (pi-dynamic-workflows)

   [verified-source for the patterns; inferred applicability]
8. **Pin and conformance-test the app-server protocol.**
   - Generate the schema per Codex release (`codex app-server generate-json-schema --experimental`) and diff it.
   - Fail fast on breaking changes; approval enums and experimental fields have changed before. [inferred from P7, P10]
9. **Per-role model and effort routing should go through app-server params, not V2 `spawn_agent` metadata.** Use `model`, `effort`, `sandbox` and `developerInstructions` on `thread/start` / `turn/start`, because V2 hides `spawn_agent`'s model and role arguments in 0.167.1 (#32705; `hide_spawn_agent_metadata=true`).
   - Native V2 also allows only 3 spawned threads per session by default (P8).
   - Note that `effort: "ultra"` adds the proactive-delegation hint to that child (V4). Use `xhigh` for children that should not fan out. [inferred from P8, V4]
10. **Reuse versus build.**
    - scasella (MIT) and ultracodex (MIT) are the closest existing engines.
    - just-every has no LICENSE file (only `plugin.json` says MIT), and neither has kky42/codex-as-mcp. Check before copying code.
    - Every project was written against an older Codex: 0.144 to 0.153. [verified-source]

---

## 5. Open questions

1. Does the OpenAI provider still reject non-strict `outputSchema` in 0.167.1? Bedrock accepted it (E-schema). Only Bedrock was tested.
2. Is 300 s just a default, or is there also a ceiling on `tool_timeout_sec`? *Partly answered:* 300 s is the effective default (a 330 s call failed at 300 s, V1), and the parser imposes no ceiling (`mcp_types.rs:686-710`). A raised value above 300 s was not run live.
3. ~~Does `codex exec resume --output-schema` actually constrain the resumed turn's output?~~ *Answered:* yes (V6).
4. Can an MCP-hosted (unsandboxed) orchestrator reliably spawn sandboxed `codex exec` or app-server children using Bedrock SSO credentials? This combines E-mcp-sandbox and E-nest5 but was not run end to end.
5. Is app-server `process/spawn` usable to launch an orchestrator outside the sandbox from a Codex-hosted session, or only by an external app-server client?
6. How do goals interact with Stop-hook continuation and with `codex exec`? Is it double continuation, and does one take precedence? *Partly answered:* in one `codex exec` run an active goal produced no continuation turn (V10). The goal-plus-Stop-hook interaction is still untested.
7. Can an `mcp_tool` hook handler call a long-running orchestrator MCP tool, and what timeout applies to hook-invoked MCP calls? *Partly answered:* an `mcp_tool` Stop hook did call the server live (V5), and the docs say "The shorter hook or server timeout applies". A long-running call was not tested.
8. Has #53799 (nested sandbox 0700 check) been fixed upstream after 0.167.1, or would a fix permit per-role sandboxes for nested children?
9. In nested children, does the read-only `~/.aws` inside the outer sandbox break SSO token refresh during long runs? This is inferred risk only.
10. Should codex-ultra fork or extend scasella or ultracodex rather than build fresh? That depends on licence, maintenance activity and the protocol delta to 0.167.1.

---

## Appendix A. Experiments (exact commands and outputs)

Common prefix for every command below unless shown otherwise:

```bash
cd /tmp/cxu-scratch-priorart/work; export CODEX_HOME=/tmp/cxu-scratch-priorart/codexhome; CB="$(readlink -f "$(command -v codex)")"
```

Every run under `/tmp` prints a harmless "WARNING: proceeding, even though we could not create PATH aliases: Refusing to create helper binaries under temporary dir "/tmp"". It is filtered below.

**E-resume** (exec resume flag surface)
```bash
timeout 30 codex exec resume --output-schema /dev/null --last hi < /dev/null
timeout 30 codex exec resume -s read-only --last hi < /dev/null
timeout 30 codex exec resume -C /tmp --last hi < /dev/null
codex exec resume --help | grep -E "^\s+-"
```
Output:
- `Output schema file /dev/null is not valid JSON` (the flag was accepted)
- `error: unexpected argument '-s' found`
- `error: unexpected argument '-C' found`
- help lists `--output-schema`, `--json`, `-o`, `-m`, `-c`, `--ephemeral` and `--skip-git-repo-check`, and has no `-s`/`-C`/`--add-dir`/`-p`.

**E-appschema**
```bash
timeout 60 codex app-server generate-json-schema --experimental --out /tmp/cxu-scratch-priorart/work/appschema < /dev/null
```
Output: 47 top-level files and 423 in `v2/`. `ClientRequest.json` has 180 methods, including `thread/start`, `thread/resume`, `thread/fork`, `thread/goal/set|get|clear`, `thread/queue/*`, `thread/inject_items`, `turn/start`, `turn/steer`, `turn/interrupt`, `process/spawn`, `process/writeStdin` and `process/kill`. `ThreadGoalSetParams` properties: `objective, origin, status, threadId, tokenBudget`.

**E-nest1/2/3** (Linux nested sandbox)
```bash
timeout 60 "$CB" sandbox -P :read-only -- /bin/true                                   # rc=0
timeout 60 "$CB" sandbox -P :workspace -- /usr/bin/env | grep -i -E "^CODEX|SANDBOX"  # CODEX_HOME=..., CODEX_SANDBOX_NETWORK_DISABLED=1 (no CODEX_SANDBOX)
timeout 60 "$CB" sandbox -P :workspace -- "$CB" sandbox -P :read-only -- /bin/true
# error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700   rc=1
```

**E-probe-paths** (what the outer ws+network sandbox allows)
```bash
timeout 60 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- /bin/sh -c 'touch /tmp/cxu-scratch-priorart/work/w1 && echo tmp-ok; touch $HOME/.aws/cxu-probe 2>&1 && echo aws-WRITABLE; rm -f $HOME/.aws/cxu-probe; curl.bin -s -o /dev/null -w "net=%{http_code}\n" https://example.com 2>&1 || echo net-fail'
```
Output: `tmp-ok`, then a `Read-only file system` error for `~/.aws`, then `net=200`.

**E-base** (outside any sandbox): `timeout 200 codex exec --skip-git-repo-check --disable memories --json "Reply with exactly the word PONG and do not run any tools."` returned `PONG`.

**E-nest4** (nested exec, network disabled)
```bash
timeout 200 "$CB" sandbox -P :workspace -- "$CB" exec --skip-git-repo-check --disable memories --json "Reply with exactly the word PONG and do not run any tools." > nest4.jsonl 2> nest4.err
```
Output: failed. The child could not load AWS credentials or reach the provider; the sandbox had `CODEX_SANDBOX_NETWORK_DISABLED=1`.

**E-nest5** (nested exec, workspace-write + network, no tools)
```bash
timeout 200 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- "$CB" exec --skip-git-repo-check --disable memories --json "Reply with exactly the word PONG and do not run any tools." > nest5.jsonl
```
Output: `{"type": "agent_message", "text": "PONG"}`, `turn.completed` with input_tokens 8495, rc 0.

**E-nest6** (nested child with its own workspace-write sandbox running a shell)
```bash
timeout 280 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- "$CB" exec --skip-git-repo-check --disable memories --json -s workspace-write "Run the shell command: echo INNER_OK . Then reply with the exact output of the command, or the exact error text if it failed." > nest6.jsonl
```
Output: `command_execution` `/bin/bash -lc 'echo INNER_OK .'`, status `failed`, exit_code 1, aggregated_output `error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700`.

**E-nest7** (nested child with danger-full-access)
```bash
timeout 280 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- "$CB" exec --skip-git-repo-check --disable memories --json -s danger-full-access "Run the shell command: touch \$HOME/.aws/cxu-probe2; echo RC=\$? . Then reply with the exact output." > nest7.jsonl
```
Output: the command ran (status `completed`), and printed `touch: cannot touch '/home/mludvig/.aws/cxu-probe2': Read-only file system` and `RC=1`. The outer sandbox still confines the child.

**E-schema** (loose output schema on Bedrock)
```bash
cat > loose.schema.json <<'EOF'
{"type":"object","properties":{"verdict":{"type":"string","enum":["pass","fail"]},"notes":{"type":"string"}},"required":["verdict"]}
EOF
timeout 200 codex exec --skip-git-repo-check --disable memories --json --output-schema loose.schema.json "Is 2+2=4? Answer with verdict pass if true. Do not run tools." > schema1.jsonl
```
Output: `agent_message` `{"verdict":"pass","notes":"2+2=4."}`, rc 0.

**E-mcp-timeout.** The server is `/tmp/cxu-scratch-priorart/tools/slow_mcp.py`: stdlib newline JSON-RPC with one tool `slow_sleep(seconds)`, logging to `work/slow_mcp.log`.
```bash
# (a) default timeout, 90 s call
timeout 400 codex exec --skip-git-repo-check --disable memories --json -c 'mcp_servers.slow.command="python3"' -c 'mcp_servers.slow.args=["-I","/tmp/cxu-scratch-priorart/tools/slow_mcp.py"]' -c 'mcp_servers.slow.default_tools_approval_mode="approve"' "Call the MCP tool slow_sleep exactly once with seconds=90. Do not call it again. Then reply with the exact tool result text, or the exact error text if it failed." > mcpt.jsonl
# (b) tool_timeout_sec=15, 40 s call
timeout 300 codex exec ... -c 'mcp_servers.slow.tool_timeout_sec=15' "Call the MCP tool slow_sleep exactly once with seconds=40. ..." > mcpt2.jsonl
```
Output:
- (a) `mcp_tool_call` status `completed`, result `DONE after 90.0 s`. The server log runs from 1794526975.9 to 1794527065.9.
- (b) `mcp_tool_call` status `failed`, error `tool call error: tool call failed for `slow/slow_sleep`\n\nCaused by:\n    timed out awaiting tools/call after 15s`. The server log shows `recv tools/call` and then `sleeping 40.0`.

**E-mcp-sandbox.** The probe is `/tmp/cxu-scratch-priorart/tools/probe_mcp.py`. It logs its CODEX*/SANDBOX env, `/proc/self/status` NoNewPrivs/Seccomp, and a `$HOME` write test.
```bash
timeout 60 codex sandbox -c 'sandbox_mode="workspace-write"' -- python3 -I /tmp/cxu-scratch-priorart/tools/probe_mcp.py < /dev/null
timeout 200 codex exec --skip-git-repo-check --disable memories --json -s workspace-write -c 'mcp_servers.probe.command="python3"' -c 'mcp_servers.probe.args=["-I","/tmp/cxu-scratch-priorart/tools/probe_mcp.py"]' "Reply with exactly PONG. Do not run tools." > probe.jsonl
```
Output:
- Under `codex sandbox`: env `{"CODEX_HOME": ...}`, `NoNewPrivs: 1`, `Seccomp_filters: 2`, home-write FAIL.
- As an MCP server: env `{}`, `NoNewPrivs: 0 | Seccomp: 2 | Seccomp_filters: 1`, `home-write OK`.
- The baseline shell, outside Codex, shows `NoNewPrivs 0`, `Seccomp_filters 1`.

**E-big-output.** The server is `/tmp/cxu-scratch-priorart/tools/big_mcp.py`. Its tool `big_result` returns 20,000 lines of `line NNNNNN filler…` plus `ENDMARK-7731`, 940,013 bytes in total.
```bash
export CODEX_ROLLOUT_TRACE_ROOT=/tmp/cxu-scratch-priorart/work/trace_big
timeout 250 codex exec --skip-git-repo-check --disable memories --json -c 'mcp_servers.big.command="python3"' -c 'mcp_servers.big.args=["-I","/tmp/cxu-scratch-priorart/tools/big_mcp.py"]' -c 'mcp_servers.big.default_tools_approval_mode="approve"' "Call the MCP tool big_result exactly once. Then answer: (1) the highest 'line NNNNNN' number you can see, (2) whether the string ENDMARK-7731 is visible to you, (3) quote verbatim any truncation notice you see. Do not run other tools." > big.jsonl
grep -o '.\{60\}tokens truncated.\{30\}' trace_big/*/payloads/9.json
```
Output:
- The event stream holds the `mcp_tool_call` with status `completed` and a 960,085-byte result.
- The request payload `9.json` is 49,350 bytes and contains `…line 000510 …223013 tokens truncated…ine 019490 filler…`.
- Model answer: "Highest visible line number: `019999`", "ENDMARK-7731 … visible: yes", "Truncation notice: `…8 tokens truncated…`".
- Correction from the adversarial pass: this was **not** a misquote. `9.json` is a `response_item` history record. The model request is `10.json` (100,858 bytes), and it contains `line 000510 …8 tokens truncated…ine 019490`. See Verification V3.

## Appendix B. Sources

- OpenAI docs (fetched 2026-11-13 into `/tmp/cxu-scratch-priorart/web/`):
  - https://developers.openai.com/api/docs/guides/responses-multi-agent
  - https://learn.chatgpt.com/docs/agent-configuration/subagents
  - https://learn.chatgpt.com/docs/hooks
  - https://learn.chatgpt.com/docs/app-server
  - https://learn.chatgpt.com/docs/codex-sdk
  - https://learn.chatgpt.com/docs/mcp-server
  - https://learn.chatgpt.com/docs/extend/mcp
  - https://learn.chatgpt.com/docs/config-file/config-reference
  - GitHub releases of openai/codex (`web/releases.json`)
- Anthropic docs:
  - https://code.claude.com/docs/en/workflows.md
  - plus sub-agents, agent-teams, settings-reference, model-config and ultrareview (`web/cc/`)
- openai/codex issues and PRs: #24721, #25446, #32705, #36973, #51964, #53799, #14115, #5116, #57196.
- Codex source: `/tmp/cxu-src/codex` @ rust-v0.167.1:
  - `codex-rs/codex-mcp/src/rmcp_client.rs:122-123`
  - `codex-rs/codex-mcp/src/connection_manager.rs:525-529`
  - `codex-rs/core/src/session/turn.rs:1783`
  - `codex-rs/codex-api/src/common.rs:405-407`
  - `codex-rs/models-manager/models.json`
  - `codex-rs/config/src/config_toml.rs:345`
  - `codex-rs/core/src/tools/handlers/multi_agents/wait.rs:95-102`
  - Added in the adversarial pass:
    - `codex-rs/rmcp-client/src/utils.rs:16-40,163-175`
    - `codex-rs/config/src/mcp_types.rs:686-710`
    - `codex-rs/models-manager/src/model_info.rs:32-44`
    - `codex-rs/core/src/mcp_tool_call/conversation_history.rs:152-155`
    - `codex-rs/core/src/config/mod.rs:260-270,1426,1716-1730,2872-2886`
    - `codex-rs/prompts/src/model_messages/multi_agent.rs:46-47`
    - `codex-rs/protocol/src/openai_models.rs:77,94`
    - `codex-rs/ext/goal/src/accounting.rs:238-245`
    - `codex-rs/ext/goal/src/extension.rs:425-440`
    - `codex-rs/ext/guardian-reviewer/src/session.rs:10-16`
    - `codex-rs/hooks/src/engine/discovery.rs:782-795`
- Repositories (clone HEADs):
  - github.com/YuanpingSong/ultracodex @ac349f8
  - github.com/scasella/claude-dynamic-workflows-codex @16524be
  - github.com/just-every/plugin-ultracode @9dde008
  - github.com/PabloNAX/ultracode-skill @bfa2d92
  - github.com/Suraj1235/open-dynamic-workflows @972bb98
  - github.com/QuintinShaw/pi-dynamic-workflows @28dcbf7
  - github.com/OnlyTerp/UltraCode-Shim @1870e58
  - github.com/Yeachan-Heo/oh-my-codex @610be90
  - github.com/kky42/codex-as-mcp @4642dff
  - github.com/leonardsellem/codex-subagents-mcp @cae1536
  - github.com/yehyakin/codex-prove @c54a592
  - github.com/rafaelob/fleet-codex @ff0f9d6
  - github.com/mrweixy/task-orchestrator @0aa51d4
  - github.com/LEO001020/codex-loop-orchestra @03ee8cc
  - github.com/TokenRollAI/claude-code-workflow-research @711518b
- READMEs only:
  - github.com/openai/codex-plugin-cc
  - github.com/mikeyobrien/ralph-orchestrator
  - github.com/umputun/ralphex
  - github.com/chaseai-yt/claudex-loop
  - github.com/anthropics/claude-plugins-official (`plugins/ralph-loop`)

---

## Verification (adversarial pass)

An independent re-check, run on 2026-11-13. It picked the most load-bearing claims, re-ran the capability claims live where possible, and re-read every other cited source. Corrections are already applied in place above; each is marked "adversarial pass".

**Setup.**
- Codex: codex-cli 0.167.1 (`/tmp/cxu-src/codex` @ rust-v0.167.1 for source), with Bedrock `global.openai.gpt-6.1-sol`.
- Claude Code: 2.1.323 via `claude-aws`.
- Scratch `CODEX_HOME=/tmp/cxu-scratch-verify07/codexhome`, a copy of `~/.codex/config.toml` with all `[mcp_servers.*]` / `[hooks.*]` tables deleted and no `hooks.json`. Hook tests used separate scratch homes (`hookhome`, `hookhome2`) holding only hooks written for this test, and `--dangerously-bypass-hook-trust`.
- The test MCP server is `/tmp/cxu-scratch-verify07/tools/vmcp.py`: stdlib newline JSON-RPC with the tools `wait(seconds)`, `env_probe()` and `big(n)`. `big(n)` returns n rows of `row NNNNNN abcdefghij×4` plus `TAIL-MARK-4242`.
- The common prefix is `cd /tmp/cxu-scratch-verify07/work; export CODEX_HOME=/tmp/cxu-scratch-verify07/codexhome`. Every codex run also had `--skip-git-repo-check --disable memories --json` and `< /dev/null`. In the commands below, `-c V…` stands for `-c 'mcp_servers.v.command="python3"' -c 'mcp_servers.v.args=["-I","/tmp/cxu-scratch-verify07/tools/vmcp.py"]' -c 'mcp_servers.v.default_tools_approval_mode="approve"'`.

### Summary

| # | Claim checked | Result | Evidence |
|---|---|---|---|
| 1 | C13: MCP default tool timeout is 300 s | confirmed (live, at the boundary) | V1 |
| 2 | C14: `tool_timeout_sec` is enforced | confirmed indirectly. The 15 s run was not repeated, but enforcement of the default at 300 s was observed | V1 |
| 3 | C15 / P4: MCP servers are unsandboxed and get no CODEX_* env | confirmed, plus the mechanism (env whitelist, `env_vars`) | V2 |
| 4 | C19 / P2: ~10k-token middle truncation; "model misquoted the notice" | truncation confirmed. **Misquote claim corrected**: the model quoted the request accurately, and the request's notice under-reports the cut. **Added**: the global limit raises the budget | V3 |
| 5 | C2 / TL;DR 1: local Codex delegates only when asked | **corrected**: `ultra` effort turns on proactive delegation in 0.167.1 | V4 |
| 6 | C6: Stop `block` continuation | confirmed (live); it continues within the same turn | V5 |
| 7 | C7: only command/mcp_tool handlers run | confirmed (live: prompt hook skipped, mcp_tool hook ran) | V5 |
| 8 | C20 / P5: `exec resume` takes `--output-schema`, not `-s`/`-C` | confirmed. Open Q3 answered: the schema does constrain the output | V6 |
| 9 | C21 / P6: Bedrock accepts a loose schema | confirmed (live, different schema) | V7 |
| 10 | C16 / C17 / P3: nested Linux sandbox gives the 0700 error | confirmed (live, both nested `sandbox` and nested `exec -s workspace-write`). For C17, the outer-network-on half was confirmed (the child answered); the network-off half was not re-run | V8 |
| 11 | C18: ultracodex nested-sandbox detection is macOS-only | confirmed (source + live env) | V8, S5 |
| 12 | C26 / §2.3 G: UltraCode = effort=xhigh + one reminder | **corrected** for CC 2.1.323 | V9 |
| 13 | Goal trick (C11) behaviour under `codex exec` | **added**: no auto-continuation in one exec run, and a 3-empty-turn guard | V10, S9 |
| 14 | C1 / TL;DR 1: "native Codex multi-agent" guidance | **corrected**: the guide is about the Responses API hosted multi-agent | S1 |
| 15 | P8: `max_concurrent_subagents` defaults to 3 | **corrected**: wrong product. Codex uses `agents.max_threads`, V1 6, V2 4-incl-root = 3 spawned | S2 |
| 16 | §2.1 #36973 description | **corrected** (conflict within one request) | S3 |
| 17 | §2.3 D oh-my-codex line cites | **corrected** (2042/2980/3072 are other block sites) | S4 |
| 18 | P2 quote attributed to `config_toml.rs:345` | **corrected** (the quote is from the docs; source wording differs) | S6 |
| 19 | P6 / C22: strict always true | **corrected** (minor: false for guardian-reviewer sessions) | S6 |
| 20 | §2.2 "canonical stop conditions" | **corrected** (minor: example prompts) | S7 |
| 21 | C8: `mcp-server` removed in 0.154.0 | confirmed | S8 |
| 22 | C9 / P10: 180 client methods, 47/423 schema files | confirmed | S8 |
| 23 | C4: `multiAgentMode` deprecated | confirmed | S8 |
| 24 | C5: #24721 maintainer reply; #25446 open | confirmed | S8 |
| 25 | C11 / C12 / repo citations (just-every, omx, scasella, kky42, leonardsellem, odw, shim, ultracodex) | confirmed (except the omx line numbers, row 17) | S10 |

### Live experiments

**V1 - 300 s MCP timeout boundary (C13, C14).**
```bash
date +%s > t330.start; timeout 580 codex exec … -c V… -c 'mcp_servers.v.env={VMCP_LOG="/tmp/cxu-scratch-verify07/work/vmcp_t330.log"}' "Call the MCP tool wait exactly once with seconds=330. Do not call it again and do not run any other tool. Then reply with the exact tool result text, or the exact error text if it failed." > t330.jsonl; date +%s > t330.end
```
Output:
- `mcp_tool_call` status `failed`, error `tool call error: tool call failed for `v/wait`\n\nCaused by:\n    timed out awaiting tools/call after 300s`.
- The server log reads `1794528705.9 recv tools/call` / `sleeping 330.0`.
- start/end are 1794528702 / 1794529009.

**V2 - MCP env whitelist and `env_vars` (C15, P4).**
```bash
timeout 250 codex exec … -s workspace-write -c V… "Call the MCP tool env_probe exactly once, then reply with its exact result text. Do not run any other tool." > probe.jsonl
timeout 60 codex sandbox -c 'sandbox_mode="workspace-write"' -- python3 -I /tmp/cxu-scratch-verify07/tools/vmcp.py --probe
timeout 250 codex exec … -s workspace-write -c V… -c 'mcp_servers.v.env_vars=["CODEX_HOME"]' "Call the MCP tool env_probe exactly once, …" > probe2.jsonl
```
Output:
- As an MCP server: `{"env": {}, "status": {"NoNewPrivs": "0", "Seccomp": "2", "Seccomp_filters": "1"}, "home_write": "home-write OK"}`. `CODEX_HOME` was exported in the parent shell but not passed through.
- Under `codex sandbox`: `{"env": {"CODEX_HOME": "/tmp/cxu-scratch-verify07/codexhome"}, "status": {"NoNewPrivs": "1", "Seccomp": "2", "Seccomp_filters": "2"}, "home_write": "home-write FAIL [Errno 30] Read-only file system: …"}`.
- With `env_vars`: `{"env": {"CODEX_HOME": "/tmp/cxu-scratch-verify07/codexhome"}, "status": {"NoNewPrivs": "0", …"Seccomp_filters": "1"}, "home_write": "home-write OK"}`.
- Source: `rmcp-client/src/utils.rs:16-40` (DEFAULT_ENV_VARS) and `163-175`; `config/src/mcp_types.rs:103-110,397-399` (`McpServerEnvVar`).

**V3 - truncation notice and raised budget (C19, P2).**
```bash
P="Call the MCP tool big exactly once with n=6000. Do not call any other tool. Then answer in three lines: (1) the highest 'row NNNNNN' number you can see, (2) whether the string TAIL-MARK-4242 is visible to you (yes/no), (3) the lowest row number that you can see immediately AFTER any gap or truncation notice, or 'none' if there is no gap."
CODEX_ROLLOUT_TRACE_ROOT=$PWD/trace_default timeout 250 codex exec … -c V… "$P" > big_default.jsonl
CODEX_ROLLOUT_TRACE_ROOT=$PWD/trace_raised  timeout 250 codex exec … -c tool_output_token_limit=200000 -c V… "$P" > big_raised.jsonl
LC_ALL=C grep -a -o -E '.{30}tokens truncated.{20}' trace_default/*/payloads/{9,10}.json
```
Output:
- Default run, answer `005999\nyes\n005539`:
  - `9.json` (49,250 bytes, keys `response_item,type`): `row 000461…66013 tokens truncated…005539`.
  - `10.json` (101,399 bytes, keys `client_metadata,include,input,model,…`, the actual request; the truncated output is `input[8]`, a `function_call_output`): `row 000461…7 tokens truncated…005539`.
- Raised run, answer `005999\nyes\nnone`, with no truncation notice in the payloads.
- Re-check of the original researcher's trace (`/tmp/cxu-scratch-priorart/work/trace_big`):
  - `9.json`: `line 000510 …223013 tokens truncated…ine 019490`.
  - `10.json` (100,858 bytes): `line 000510 …8 tokens truncated…ine 019490`.

  So the model's "…8 tokens truncated…" was an accurate quote of what it was sent.
- Source: `models-manager/src/model_info.rs:32-44` (the global limit replaces `truncation_policy`); `core/src/mcp_tool_call/conversation_history.rs:152-155` (the per-tool limit is `.min(max_output_tokens)`).

**V4 - `ultra` effort turns on proactive delegation (C2).**
```bash
for e in high ultra; do CODEX_ROLLOUT_TRACE_ROOT=$PWD/trace_eff_$e timeout 200 codex exec … -c model_reasoning_effort=$e "Reply with exactly the word PONG and do not run any tools." > eff_$e.jsonl & done; wait
# then, per request payload: reasoning field, and presence of "Proactive multi-agent delegation is active" / "Do not spawn sub-agents unless the user"
```
Output:
- `high`: `4.json reasoning= {'effort': 'high'} | proactive: False | explicit-only: True`.
- `ultra`: `4.json reasoning= {'effort': 'xhigh'} | proactive: True | explicit-only: False`.
- Both answered `PONG`.
- Source: `prompts/src/model_messages/multi_agent.rs:46-47`; `protocol/src/openai_models.rs:77,94,161,513,916`.

**V5 - Stop-hook continuation and handler types (C6, C7).**
- The hook `/tmp/cxu-scratch-verify07/tools/stop_hook.py` returns `{"decision":"block","reason":"Continuation from Stop hook: now reply with exactly the word CONTINUED-ZEBRA and nothing else."}` on its first call and `{}` afterwards. `hookhome/hooks.json` registers it as a `Stop` command hook.
```bash
export CODEX_HOME=/tmp/cxu-scratch-verify07/hookhome; timeout 250 codex exec … --dangerously-bypass-hook-trust "Reply with exactly the word FIRST and do not run any tools." > stop1.jsonl
export CODEX_HOME=/tmp/cxu-scratch-verify07/hookhome2; timeout 250 codex exec … --dangerously-bypass-hook-trust "Reply with exactly the word HELLO and do not run any tools." > stop2.jsonl
```
- `hookhome2/hooks.json` has two Stop hooks: `{"type":"prompt","prompt":"Say BANANA"}` and `{"type":"mcp_tool","server":"v","tool":"env_probe","input":{},"timeout":30}`. `[mcp_servers.v]` is set in that home's config.

Output:
- stop1: one `turn.started`, then `agent_message` `FIRST`, `agent_message` `CONTINUED-ZEBRA`, and one `turn.completed`.
- Hook log: call#1 `"turn_id":"01a1d244-2475-…","stop_hook_active":false,"last_assistant_message":"FIRST"`; call#2 has the same `turn_id`, `"stop_hook_active":true,"last_assistant_message":"CONTINUED-ZEBRA"`.
- stop2: an `error` item `skipping prompt hook in /tmp/cxu-scratch-verify07/hookhome2/hooks.json: prompt hooks are not supported yet`, then `HELLO`. The vmcp log shows `recv tools/call` and `probe {...}`, so the mcp_tool Stop hook ran.
- Source: `hooks/src/engine/discovery.rs:782-795`.

**V6 - `exec resume --output-schema` constrains output (C20, Q3).**
```bash
cd resume; # s.json = {"type":"object","properties":{"color":{"type":"string","enum":["red","blue"]},"count":{"type":"integer"}},"required":["color","count"],"additionalProperties":false}
timeout 200 codex exec … "Remember the number 7. Reply with just OK." > r1.jsonl
timeout 200 codex exec resume … --output-schema s.json "$TID" "What number did I ask you to remember? Answer in prose, in a full sentence." > r2.jsonl
timeout 30 codex exec resume -s read-only --last hi ; … -C /tmp … ; … --add-dir /tmp … ; … -p foo … ; … --output-schema /dev/null …
```
Output:
- r1 `OK`; r2 `{"color":"blue","count":7}`. Both use thread `01a1d240-d652-7c41-83c8-f7eeb58a8eb7`.
- `error: unexpected argument '-s' found`, the same for `-C`, `--add-dir` and `-p`.
- `Output schema file /dev/null is not valid JSON: EOF while parsing a value at line 1 column 0`.
- `resume --help` also lists `--dangerously-bypass-approvals-and-sandbox`, `--dangerously-bypass-hook-trust`, `--worktree`, `--ignore-user-config`, `--ignore-rules`, `--strict-config`, `--enable/--disable` and `-i`.

**V7 - loose schema on Bedrock (C21).**
```bash
# loose.json = {"type":"object","properties":{"verdict":{"type":"string","enum":["pass","fail"]},"notes":{"type":"string"},"extra":{"type":"object"}},"required":["verdict"]}
timeout 200 codex exec … --output-schema loose.json "Is 3+3=6? Give verdict pass if true. Do not run tools." > loose.jsonl
```
Output: `{"verdict":"pass","notes":"3+3=6."}`, with no error in stderr.

**V8 - nested Linux sandbox (C16, C17, C18).**
```bash
CB="$(readlink -f "$(command -v codex)")"
timeout 60 "$CB" sandbox -P :read-only -- /bin/true                                  # rc=0
timeout 60 "$CB" sandbox -P :workspace -- /usr/bin/env | grep -iE "^CODEX|SANDBOX"   # CODEX_HOME=…, CODEX_SANDBOX_NETWORK_DISABLED=1
timeout 60 "$CB" sandbox -P :workspace -- "$CB" sandbox -P :read-only -- /bin/true    # 0700 error, rc=1
timeout 60 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- "$CB" sandbox -c 'sandbox_mode="workspace-write"' -- /bin/echo INNER   # 0700 error, rc=1
timeout 280 "$CB" sandbox -c 'sandbox_mode="workspace-write"' -c sandbox_workspace_write.network_access=true -- "$CB" exec … -s workspace-write "Run exactly this shell command once: echo NESTED_WS_OK . Then reply with the exact output, or the exact error text if it failed." > nest6.jsonl
```
Output:
- The nested `sandbox` calls print `error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700`.
- nest6: `command_execution` `/bin/bash -lc 'echo NESTED_WS_OK .'`, `exit_code 1`, `status failed`, with the same 0700 error. The nested child did reach the model, because it replied.
- There is no `CODEX_SANDBOX` variable inside bwrap. Source: `core/src/sandboxing/mod.rs:172-181` sets `CODEX_SANDBOX=seatbelt` only under `#[cfg(target_os="macos")]`, and `uds/src/daemon_directory.rs:15-38` holds the 0700 check.

**V9 - CC 2.1.323 ultracode (C26).**
```bash
cd /tmp/cxu-scratch-verify07/ccwork; timeout 300 claude-aws -p --settings '{"ultracode":true}' --effort low --output-format stream-json --verbose --max-turns 1 "Reply with exactly the word PONG. Do not use any tools." > cc1.jsonl
```
Output:
- init: session `44c64705-1440-40f5-aea5-1df27af832e5`, `claude_code_version` 2.1.323, result `PONG`.
- The session transcript holds the attachment `{'type': 'ultra_effort_enter', 'reminderType': 'full'}`, then two meta user messages: `<command-name>workflow-authoring</command-name>` and an 18,146-byte message starting `# Workflow authoring reference`.
- The transcript's request record does not log effort. The claim that effort stays `low` rests on the docs: `model-config.md:671`, "Turning ultracode on or off with `/effort` or the `ultracode` setting leaves the effort level unchanged", and `:679`, "Before v2.1.284, turning on ultracode set the session to `xhigh` effort".

**V10 - goal under `codex exec` (Q6, C11 context).**
```bash
mkdir -p ../goalwork && cd ../goalwork; timeout 400 codex exec … "Call the create_goal tool with objective 'Write the word ALPHA to file a.txt, then in a later turn write BETA to b.txt, then mark the goal complete with update_goal'. After creating the goal, END YOUR TURN IMMEDIATELY without doing any of the work and without calling any other tool. Reply only: GOAL-CREATED." > goal1.jsonl
```
Output:
- rc 0, with one `turn.started` / `turn.completed` and `GOAL-CREATED.`.
- The rollout shows `function_call create_goal` → `{"goal":{…"status":"active","tokensUsed":0…}}`.
- No second turn ran, and no `a.txt` was created.

### Source and doc re-checks (no live run)

- **S1** (C1, TL;DR 1): live re-fetch of https://developers.openai.com/api/docs/guides/responses-multi-agent. It documents `multi_agent.enabled` on `client.beta.responses`, a Responses API feature, not Codex CLI. Corrected.
- **S2** (P8):
  - `max_concurrent_subagents` appears only in that Responses guide.
  - Codex: `core/src/config/mod.rs:260-270` gives `DEFAULT_AGENT_MAX_THREADS=Some(6)`, `…V2_MAX_CONCURRENT_THREADS_PER_SESSION=4`, wait min/default/max 10,000/30,000/3,600,000 ms, and `DEFAULT_AGENT_MAX_DEPTH=1`.
  - `mod.rs:1716-1730` gives V2 effective = per-session − 1. `mod.rs:2872-2886` maps `max_threads` to V2 as `saturating_add(1)`.
  - `config_toml.rs:765-780` has `#[serde(alias = "max_threads")] max_concurrent_threads_per_session`.
  - The live re-fetch of the subagents doc states no numeric thread default. Corrected.
- **S3** (#36973): `gh issue view 36973 -R openai/codex` gives the title "Multi-agent prompt contains conflicting delegation guidance" (OPEN). The body says the conflicting fragments are in "the same request". Corrected.
- **S4** (omx): `codex-native-hook.ts` has 27 `decision: "block"` sites.
  - 2042 is `sloppy_fallback_diff_audit`, and 2980/3072 are team-worker blocks.
  - Mode/phase continuation is at about 3246/3258, and `ralph_completion_audit` at about 21669.
  - The file is 23,317 lines; package v0.22.6. Line numbers corrected; size confirmed.
- **S5** (C18): ultracodex `docs/operations.md:158-173` and `src/executor/codex.ts:41` (`process.env.CODEX_SANDBOX === "seatbelt"`) key on `CODEX_SANDBOX=seatbelt`, which is macOS-only per V8. Confirmed.
- **S6** (P2, P6):
  - `config_toml.rs:345` reads "Token budget applied when storing tool/function outputs in the context manager". The quote in the report is from `web/config-file_config-reference.txt:1701`. `models.json`: all 12 models use `tokens/10000`.
  - `turn.rs:1782-1785` sets `output_schema_strict: !crate::guardian::is_basic_session_source(...)`, and `ext/guardian-reviewer/src/session.rs:10-16` is true only for the guardian reviewer.
  - Both corrected.
- **S7** (§2.2): `workflows.md:247,279` are inside example prompts. Corrected (minor). Limits and ultracode facts were added from `workflows.md:129-136,152-157,311,324,352-358,444-450` and `model-config.md:669-690`. A live re-fetch of https://code.claude.com/docs/en/workflows.md re-confirmed the quoted passages.
- **S8**:
  - `codex --help` lists no `mcp-server` subcommand, and `codex mcp-server --help` falls through to top-level help. #42993 is in the 0.154.0 notes (merged 2026-09-05).
  - The app-server schema in `work/appschema` has 47 top-level files and 423 under `v2/`, and `ClientRequest.json` has 180 methods. `multiAgentMode` carries both phrasings, "@deprecated Ignored. Use Ultra reasoning effort…".
  - #24721: the etraut-openai reply is as quoted. #25446 is open.
  - Release notes: 0.133.0 goals on by default; 0.151.0 #41183; 0.155.0 daemon recovery and #44320; 0.166.0 #57196 (merged 2026-10-26). #5116 was closed on 2025-10-17; #53799 and #51964 are open.
  - `features.code_mode` is "under development and off by default".
  - All confirmed.
- **S9** (goals): `ext/goal/src/spec.rs:9-11` has `get_goal/create_goal/update_goal`. `ext/goal/src/accounting.rs:238-245` returns `(inner.consecutive_empty_turns >= 3).then_some(goal_id)`. `ext/goal/src/extension.rs:425-440` stops the goal on UsageLimit/TurnError. Added.
- **S10** (repos): all confirmed.
  - just-every: `SKILL.md:117` quote; 17,870 bytes; no LICENSE file; `ultracode-engine.js:798`.
  - scasella: `README:541`, `README:565` ("0.144.0").
  - kky42: `server.py:31` (8 h); no LICENSE file; README 60 s quote.
  - leonardsellem: `README:121`.
  - odw: `README:203`.
  - UltraCode-Shim: `README:38-39`.
  - `hide_spawn_agent_metadata: true` at `core/src/config/mod.rs:1426`.
- **Live re-fetch of https://learn.chatgpt.com/docs/agent-configuration/subagents.** Local releases delegate on request. Subagents inherit the sandbox "including changes made with /permissions or --yolo".

### Unverifiable or not re-checked

- Star counts (point-in-time GitHub API values).
- README-only projects: TokenRollAI, pi-dynamic-workflows, codex-plugin-cc, ralph-orchestrator, ralphex, claudex-loop and the description-only entries.
- "Subagent hooks use the parent session id" (docs only; not tested live).
- Per-role sandbox inheritance for custom agents (docs and #32705 only).
- E-nest7 (`danger-full-access` nested child still confined) and E-nest4 (nested exec without network fails). Neither was re-run.
- `process/spawn` running "outside Codex's sandbox" (docs only).
- Strict-schema rejection on the OpenAI provider (only Bedrock is available here).
- Whether CC ultracode keeps `--effort low` on the wire (the transcript does not log effort; docs only).
- Whether goal continuation never runs under `codex exec` (one run only, and the mechanism was not traced in source).
