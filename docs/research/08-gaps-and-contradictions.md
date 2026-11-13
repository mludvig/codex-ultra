# 08 - Gaps and contradictions across reports 01-07 (completeness critic)

Scope: I read reports 01-07, cross-checked load-bearing claims against the Codex 0.167.1 source (`/tmp/cxu-src/codex/codex-rs`, read-only) and the CC strings dump, and ran four small live experiments.

Scratch setup:
- Everything ran under `/tmp/cxu-scratch-critic/`.
- Each `CODEX_HOME` (`codexhome`, `codexhome_e1`, `codexhome_e2`, `codexhome_e3`) is a copy of `~/.codex/config.toml` with every `[mcp_servers.*]` / `[hooks.*]` table removed. `features.memories` is set to false, except in `codexhome_e2` (see F5).
- Only hooks I wrote (`scripts/hook.py`) were used with `--dangerously-bypass-hook-trust`.
- Every run used `timeout 300` and `</dev/null`.

Tags: [verified-source] = read in source/strings; [verified-experiment] = observed live in this pass (or re-measured from an earlier pass's artifact); [inferred] = reasoning.

---

## 1. TL;DR

- **Cross-model children work in code mode.** 03 says V2 cannot deliver a task to a child on a different model on Bedrock, because spawn messages are encrypted `pv_` tokens. That holds only for *direct* model tool calls. A `collaboration__spawn_agent({model:"global.openai.gpt-6-luna", reasoning_effort:"low"})` issued from a code-mode `exec` cell delivered a plaintext NEW_TASK, and the luna child answered `LUNA-OK-4417` (E2). This removes 03's "do not mix models in native V2" constraint for any runtime that spawns from JS. [verified-experiment]
- **V2 `spawn_agent` does expose `model` and `reasoning_effort` by default; 07 is wrong.** `hide_spawn_agent_metadata` strips those fields only in the V1 builder. The V2 builder removes them only when `expose_spawn_agent_model_overrides=false`, which defaults to true. 07's recommendation 9 ("V2 hides model and role arguments") rests on a misreading. [verified-source + 03 exp26/E2 verified-experiment]
- **An MCP-hosted orchestrator can launch properly sandboxed `codex exec` children end-to-end with the user's SSO profile (E1).**
  - The MCP server process is unsandboxed (`NoNewPrivs 0`).
  - The child's shell ran inside bwrap+seccomp (`NoNewPrivs 1`, `Seccomp_filters 2`, daemon dir masked) and created its file.
  - There was no 0700 error and no credential forwarding was needed, because `HOME` is on the whitelist.
  - 07's "0700" failure applies only to nesting inside a Codex *shell* sandbox. [verified-experiment]
- **Children inherit the root's `developer_instructions`** (E2: marker `DIMARK-7731` appeared in the luna child's request, with `fork_turns:"none"`). The off-switch is `features.multi_agent_v2.subagent_developer_instructions` (`core/src/agent/child_config.rs:153-162`). A standing mode placed in `developer_instructions` would otherwise recurse into every child. [verified-experiment + verified-source]
- **Hook coverage for a standing mode:**
  - `UserPromptSubmit` does not fire for spawned children; their input is `InterAgentCommunication` (`hook_runtime.rs:707-745`; E2).
  - `SubagentStart` does fire for children, carries `model`, and its `additionalContext` reaches them.
  - `SessionStart` re-fires with `source:"compact"` after auto-compaction, and its context is re-injected. The earlier `UserPromptSubmit` context was compacted away (E3).
  - Codex's own **memory-consolidation agent** also fires `SessionStart` and `UserPromptSubmit` (E2 log).
  [verified-experiment + verified-source]
- **A `codex -p ultra` profile-style standing mode costs daemon attachment.** 04 proposes `codex -p ultra` as the standing mode. But `--profile`, `--dangerously-bypass-hook-trust` and any non-feature `-c` override (such as 06's `-c model_catalog_json=...`) all push the TUI off the daemon (05 L606-608). That loses 05's socket `turn/start` injection path, leaving only `codex queue`, which waits for a ~10 s watcher. Nobody connected these two findings. [verified-source via 05 + inferred]
- **Long MCP calls cannot extend their own timeout.** MCP progress notifications are only logged (`rmcp-client/src/logging_client_handler.rs:63-72`). They do not reset the 300 s default timeout (`codex-mcp/src/rmcp_client.rs:123`; only elicitation pauses the clock, `rmcp-client/src/rmcp_client.rs:251-294`), and they are not surfaced to the model or the UI. This confirms 07's advice to use async start/poll tools or a raised `tool_timeout_sec`. [verified-source]
- **Three report-to-report errata are now settled:**
  - ultra's wire effort *was* captured: `xhigh`, accepted by Bedrock. This answers 04 OQ7 and 05 OQ10.
  - 05's §2.7/§3 tables describe V1 tools as the active surface; the catalog actually selects V2.
  - The skill size is 16,995 chars / 17,170 bytes; 07's "18,146 bytes" is wrong when re-measured on 07's own transcript.
  [verified-experiment / verified-source]
- **Still unresolved and load-bearing:**
  - code mode inside the TUI and app-server;
  - how reliably the model pastes a bootstrap cell verbatim;
  - `followup_task` on an LRU-unloaded child;
  - the end-to-end latency/cost of an MCP orchestrator that runs at least 5 minutes;
  - whether hooks or code mode behave the same on the user's managed 0.167.2 daemon.

---

## 2. Contradictions between reports (and their resolution)

### C1. V2 `spawn_agent` model/effort parameters: present (03, 06) vs hidden (07)
- 07 L100: "`hide_spawn_agent_metadata=true` removes `agent_type`, `model`, `reasoning_effort` and `service_tier` from `spawn_agent`"; L463 and L567 build recommendation 9 on this.
- What the source actually does:
  - `hide_spawn_agent_metadata_options()` (`core/src/tools/handlers/multi_agents_spec.rs:686-690`) is called only from `create_spawn_agent_tool_v1` (L85). [verified-source]
  - `create_spawn_agent_tool_v2` (L108-132) removes `model`/`reasoning_effort` only `if !options.expose_spawn_agent_model_overrides`. `hide_agent_type_model_reasoning` changes only the guidance text (L122) and the spawn *result* shape (`multi_agents_v2/spawn.rs:183`, `HiddenMetadata{task_name}`). [verified-source]
  - The defaults are `hide_spawn_agent_metadata: true` and `expose_spawn_agent_model_overrides: true` (`core/src/config/mod.rs:1426-1427`). [verified-source]
- The live evidence agrees with 03: exp26 shows `model`/`reasoning_effort` disappear only with `expose_spawn_agent_model_overrides=false`. In E2 a V2 spawn with `model` + `reasoning_effort` was honoured: the child's request had `"model":"global.openai.gpt-6-luna","reasoning":{"effort":"low"}`. [verified-experiment]
- **Resolution:** 03 and 06 are right and 07 is wrong. 07's recommendation 9 needs restating: per-agent model routing *is* available through V2 spawn. It is just unusable via direct tool calls on Bedrock, because of encryption (C2).

### C2. Cross-model V2 children: "fail on this provider" (03 §2.6, L41) vs code mode (06, not tested)
- 03 tested only direct model tool calls. In those, `message` is `"encrypted": true` (`multi_agents_spec.rs:217/250/656`) and becomes a `pv_` token that only a same-model child can read.
- E2 issued spawns from a code-mode cell instead (`--enable code_mode -c features.multi_agent_v2.non_code_mode_only=false`):
  - Result: `SPAWNS=[{"task_name":"/root/luna1"},{"task_name":"/root/same1"}]`, then `LIST=... "/root/luna1","agent_status":{"completed":"LUNA-OK-4417"} ... "/root/same1" ... {"completed":"SAME-OK-9902"} t=5166`.
  - The luna child's request (`trace-e2/.../payloads/26.json`, `input[6]`) is a plaintext `agent_message`: `Message Type: NEW_TASK\nTask name: /root/luna1\nSender: /root\nPayload:\nReply with exactly the text: LUNA-OK-4417 . Do not call any tools.` [verified-experiment]
- **Resolution:** the limitation is specific to the direct-tool path. 03's implications 3(a)-(c) ("do not mix models in native V2"; "prefer one `codex exec -m` per agent") are no longer forced for a code-mode runtime.

### C3. "The host cannot spawn a child with a host-written prompt" (04 L424, §4.3) vs code mode (06)
- 04: "The host cannot spawn a child programmatically through any documented CLI extension point; the delegation prompt is opaque."
- 06's trace (`/tmp/cxu-scratch-cmverify/trace-v2-spawn/.../payloads/21.json`, 0 `pv_ey` occurrences) and E2 show that JS text authored by codex-ultra becomes the child's exact plaintext task. [verified-experiment]
- **Caveat:** the model must still submit the cell, and no app-server method runs a code-mode cell directly (a grep for `code_mode`/`codeMode` in `app-server-protocol/src/protocol/{common.rs,v2/*.rs}` finds nothing). [verified-source]
- **Resolution:** the statement holds for documented extension points but not for code mode. The host *can* fully author spawns, as long as the model reliably pastes a bootstrap (see G2).

### C4. 05 presents V1 as the active collab surface; 03 and 06 show V2
- 05 L754 lists `spawn_agent, send_input, wait, close_agent, resume_agent` with `spawn_agent{agent_type, model, reasoning_effort, fork_context}`. L755 says multi-agent v2 is "Stable, **off**". L784 lists `resume_agent` as the resume path.
- 03 L38/L90 and 06 L48/L494 show the model catalog's `multi_agent_version:"v2"` selects V2 for every gpt-6\*, gpt-5.6-sol and gpt-5.6-terra entry; only gpt-5.6-luna is v1. I re-listed `/tmp/cxu-scratch-cmverify/catalog_orig.json`: all `global.`/`us.` gpt-6\* entries are v2. [verified-experiment]
- **Resolution:** 05's tables describe the feature flags, not the effective surface. With the default model there is no `resume_agent`/`close_agent`, and spawn takes `task_name`/`message`/`fork_turns`.

### C5. ultra wire effort "not captured" (04 OQ7 L716, L863; 05 OQ10 L855)
- 03 exp12/v06 (L230, L517) and 07 V4 (L90) captured `reasoning: {'effort': 'xhigh'}` for `model_reasoning_effort=ultra`, and Bedrock accepted it. `Ultra` maps to the catalog's `multi_agent_reasoning_effort`, then `Max` (`protocol/src/openai_models/reasoning_effort.rs:10-40`). [verified-experiment by 03/07; verified-source]
- **Resolution:** both open questions are answered. ultra = proactive delegation text + `xhigh` on the wire, and it works on Bedrock.

### C6. Size of the auto-loaded authoring skill: 16,995 chars (02) vs 18,146 bytes (07 L912)
- `/tmp/cxu-scratch-ultracode/authoring-ref.txt` is 16,995 chars / 17,170 UTF-8 bytes.
- I re-measured 07's own transcript (`~/.claude/projects/-tmp-cxu-scratch-verify07-ccwork/44c64705-....jsonl`, read only). The `# Workflow authoring reference` message is exactly 16,995 chars / 17,170 bytes, and the extracted reference is identical with no prefix or suffix. [verified-experiment]
- **Resolution:** 02 is right and 07's byte count is wrong. The two runs loaded the same text.

### C7. CC workflow concurrency: "min(16, CPUs-2)" and "~10 at any moment" (skill text, 02 L238) vs engine
- 01 (L78, L820) verified `min(16, max(2, availableParallelism-2))` live: 4 on this 6-CPU box, X3 journal. The env override is real: `rr=i.CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS??vi` at byte 47058491 of `cc-strings.txt`. [verified-source + 01 verified-experiment]
- **Resolution:** the "~10" is model-facing prose, not a number to copy. codex-ultra should mirror the engine formula and document it accurately.

### C8. What 07 says an MCP-hosted orchestrator needs (07 §4 item 4) vs E1
- 07: an MCP-hosted orchestrator "must be passed `CODEX_HOME`, provider and credential env explicitly" [inferred there].
- E1: with the user's profile-based SSO (`[model_providers.amazon-bedrock-runtime.aws] profile=...`), the whitelisted `HOME` was enough for the child to authenticate. Only the non-default `CODEX_HOME` had to be supplied (my server set it in code). [verified-experiment]
- Env-based credentials such as `AWS_BEARER_TOKEN_BEDROCK` or `AWS_REGION` are not on the whitelist (`rmcp-client/src/utils.rs:163-175`), so they would need `env_vars`. [verified-source]
- **Resolution:** this is a refinement, not an error. Forward credentials only for env-based auth.

### C9. Goals under `codex exec`: "aborted" (04 L562) vs "mechanism not traced" (07 V10)
- 04 has the mechanism: `task_started{turn_trigger:"goal"}` followed 13 ms later by `turn_aborted{reason:"interrupted"}` (rollout). 07 only saw that no continuation happened.
- `exec/src/lib.rs:1128` also sets `defer_goal_continuation: !config.ephemeral`. [verified-source]
- **Resolution:** the two reports are consistent and 04 is more precise. A goal-based standing mode does not work in `exec`.

### C10. Recommendations diverge (not a factual contradiction, but it must be decided)
- 03 §4.1, 05 §4.1 and 07 §4.1 recommend an external driver (`codex exec` or app-server).
- 06 §4.1 recommends a JS runtime inside one code-mode cell.
- 04 §4.1-4 recommends a profile + hooks + an MCP "brain".
- 03's argument against native V2 leaned on the cross-model failure (C2) and the missing barrier/schema.
- **Resolution:** the cross-model premise is gone for code mode. The barrier, schema and journal gaps remain and must be supplied by codex-ultra's JS runtime (06 §4.4-6).

---

## 3. New findings from this pass

### F1. E2 - code-mode cross-model spawn, developer-instruction inheritance, hook coverage
Command (`/tmp/cxu-scratch-critic/scripts/run.sh e2 scripts/e2.js codexhome_e2 --enable code_mode -c features.multi_agent_v2.non_code_mode_only=false --dangerously-bypass-hook-trust`):
- `codexhome_e2/config.toml` has `developer_instructions = "DIMARK-7731: ..."`.
- `hooks.json` logs SessionStart, UserPromptSubmit, SubagentStart, SubagentStop and Stop. The first three return `additionalContext: "HOOKCTX-<tag>"`.

Results:
- Exit 0. Both children completed (see C2). [verified-experiment]
- The luna child's request (`payloads/26.json`):
  - `model: global.openai.gpt-6-luna`, `reasoning: {effort: low}`;
  - tools `['exec','wait','exec_command','write_stdin','request_user_input','clock','apply_patch','view_image','collaboration','get_goal','create_goal','update_goal']`, so the child has code mode and collab tools and could recurse;
  - `input[1]` contains `DIMARK-7731`;
  - `input[5]` = `HOOKCTX-SUBSTART`;
  - `prompt_cache_key` equals the *root* session id.
  [verified-experiment]
- Hook log (`/tmp/cxu-scratch-critic/hook-events.log`):
  - root: `SessionStart{source:"startup"}`, then `UserPromptSubmit`;
  - two `SubagentStart` events, carrying `model:"global.openai.gpt-6-luna"` and `"global.openai.gpt-6.1-sol"` respectively;
  - two `SubagentStop`, then root `Stop`;
  - **no `UserPromptSubmit` for either child.**
  [verified-experiment]
- The same log shows a second session, `01a1d261-7324…`, firing `SessionStart{source:"startup"}` and `UserPromptSubmit`. It has `model:"global.openai.gpt-5.6-terra"`, `cwd:".../codexhome_e2/memories_v2"`, `transcript_path:null`, `permission_mode:"bypassPermissions"` and prompt "Consolidate the supplied rollout summaries into `memory_summary.md`…". This is Codex's memory-consolidation agent, and it ran because `features.memories=true` in the copied config. A standing-mode hook would inject into it as well. [verified-experiment]
- Source:
  - Children start from the parent's config, with `config.developer_instructions = turn.developer_instructions.clone()`. Under V2 that is replaced by `multi_agent_v2.subagent_developer_instructions` when that is set (`core/src/agent/child_config.rs:133-162`).
  - Role `developer_instructions` win when the child has a role (`child_config.rs:72-84`).
  - `UserPromptSubmit` runs only for `TurnInput::UserInput`; `InterAgentCommunication` returns no hook (`hook_runtime.rs:707-745`).
  [verified-source]

### F2. E1 - MCP server launches a sandboxed `codex exec` child (`scripts/mcp_e1.py`)
- Parent: `codex exec -s read-only` with `[mcp_servers.e1] command="python3" args=["-I", ".../mcp_e1.py"] tool_timeout_sec=280 default_tools_approval_mode="approve"`.
- The tool runs `codex exec --skip-git-repo-check -s workspace-write --json` with `CODEX_HOME=/tmp/cxu-scratch-critic/codexhome`.
- Result (`mcp_e1.log`):
  - `rc 0`, `secs 9.9`, `file_exists: true`;
  - child shell output `NoNewPrivs:\t1\nSeccomp:\t2\nSeccomp_filters:\t2\nd--------- 2 mludvig mludvig 40 ... /tmp/codex-daemon-1000\nCHILD-SHELL-OK .`;
  - `server_env_keys: ["HOME","LANG","LOGNAME","PATH","SHELL","TERM","USER"]`;
  - `server_status: {"NoNewPrivs":"0","Seccomp":"2","Seccomp_filters":"1"}`.
  [verified-experiment]
- What this establishes:
  - The MCP server is unsandboxed, as 07 found.
  - The child applies its own bwrap sandbox, including the daemon-dir mask (05 L699), and reaches Bedrock through the SSO profile.
  - The first E1 run (6.6 s, plain `touch`) gave the same success.
- The child prints `WARNING: ... Refusing to create helper binaries under temporary dir "/tmp"` whenever `CODEX_HOME` is under `/tmp`. It is harmless. [verified-experiment]

### F3. E3 - SessionStart after auto-compaction
- `codexhome_e3` + my hooks + `-c model_auto_compact_token_limit=30000`, with three `seq` tool calls.
- The hook log has `SessionStart{source:"startup"}`, `UserPromptSubmit`, `SessionStart{source:"compact"}` and `Stop`. The rollout has one `"type":"compacted"`. [verified-experiment]
- The post-compaction request (`trace-e3b/.../payloads/26.json`, 8 items) contains:
  - the developer prompts, including the `<multi_agent_mode>` text;
  - the environment context and the original user message;
  - an encrypted `compaction` item (`encrypted_content: "smry_…"`);
  - `input[7]` = developer `HOOKCTX-SESSIONSTART`.
  - The earlier `HOOKCTX-UPS` is **gone** (count 0; it was 1 in every pre-compaction request).
  [verified-experiment]
- Source: `core/src/session/mod.rs:4681` queues `SessionStartSource::Compact`. Children skip it (`hook_runtime.rs:139-154`: a `SubAgent` with a non-Startup/Fork source returns false). [verified-source]
- An E3 run with limit 40000 did not compact [verified-experiment]. That is presumably because the last request stayed under the limit [inferred; per-request size not measured].

### F4. MCP progress and timeout
- `on_progress` only `info!`-logs (`rmcp-client/src/logging_client_handler.rs:63-72`).
- `McpToolCallProgressNotification` is constructed only in TUI tests (`tui/src/app/thread_events.rs:944`, inside `#[cfg(test)]` from L651).
- The call timeout is an active-time timer that pauses only during elicitation (`rmcp-client/src/rmcp_client.rs:251-294`); the default is 300 s (`codex-mcp/src/rmcp_client.rs:123`).
- [verified-source] Progress therefore cannot keep a long MCP call alive or visible.

### F5. Smaller facts
- **`Persistent` effort:**
  - It exists (`protocol/src/openai_models.rs:68-81`) and is sent as `"disabled"` (04 L520).
  - No Bedrock catalog entry lists it in `supported_reasoning_levels`; the levels are `low…max` plus `ultra` (luna has no `ultra`).
  - [verified-experiment, catalog listing] It is not a viable switch here.
- **Memory consolidation** in the copied user config spawns a gpt-5.6-terra agent in the background of every scratch run. The scratch homes in 04/E1/E3 set `features.memories=false`; codex-ultra's own homes should do the same, or hooks must filter it out (F1).

---

## 4. Gaps nobody researched (load-bearing, still open)

- **G1. Code mode outside `codex exec`.** 06 tested code mode only under exec, so its behaviour in the TUI is unknown:
  - whether long cells survive across turns;
  - whether `wait` works;
  - whether the "under-development" warning blocks anything.
  The same is unknown for app-server threads. A standing mode lives in the TUI. [open]
- **G2. Bootstrap reliability.** Every code-mode design depends on the model pasting a fixed cell verbatim. Every test was a single "tooling test" prompt. Nobody measured compliance under a real user task, inside a long context, or after compaction. A catalog `exec` description override (06 §4.2) is the proposed lever, but it is untested for compliance. [open]
- **G3. `followup_task` on an LRU-unloaded child** (06 §4.5), and schema-retry semantics in general. [open]
- **G4. Long MCP orchestrator calls end-to-end.** Several things are unmeasured:
  - a 5-30 minute `tool_timeout_sec` call;
  - TUI responsiveness while it runs;
  - Esc/interrupt propagation to the server and its child processes.
  The async start/poll alternative is also unprototyped. [open]
- **G5. Parent context cost under fan-out.** Every child's FINAL_ANSWER is injected into the parent (06 §2.8). Nobody measured parent growth at 20-50 agents, or whether children stay compliant with instructions to answer briefly. The same question applies to the root `prompt_cache_key` that children share (F1). [open]
- **G6. Managed 0.167.2 daemon parity.** All experiments ran on the 0.167.1 CLI. The user's TUI attaches to a 0.167.2 daemon, which nobody contacted, by rule. Hook, code-mode and catalog behaviour there is unverified. [open]
- **G7. Trust bootstrap for codex-ultra hooks without `--dangerously-bypass-hook-trust`.** 04 documents the hash scheme. Nobody installed hooks into a non-scratch home via computed hashes and confirmed they run in a daemon-attached TUI. [open]
- **G8. OpenAI direct provider.** Bedrock accepts non-strict schemas (05 L237) and drops `encrypted_function_args`. On OpenAI the plaintext path (`router.rs:69-85`) and strict schemas may change C2/C5. This is not testable here. [open]
- **G9. Recursion control in code mode.** Children get `exec` + `collaboration` (F1), so nested fan-out is possible. Several things are untested:
  - whether `subagent_developer_instructions` plus `subagent_usage_hint_text` stops grandchildren from re-running the bootstrap;
  - how `max_concurrent_threads_per_session` (root-inclusive) caps it;
  - how the single shared code-mode host's OOM (06 §2.5) behaves under nesting.
  [open]
- **G10. Approvals inside code mode under the user's `approvals_reviewer = "auto_review"`.** Nested shell or patch calls go through the guardian (06 §4.9), but nobody measured that latency or denial behaviour for many parallel children. [open]

---

## 5. Implications for codex-ultra

- **(a) Model-driven native multi-agent + skills/AGENTS.md.**
  - Still non-deterministic: there is no barrier, schema, journal or budget, and `wait_agent` returns no content.
  - Cross-model routing works only via code mode (C2), not via direct calls.
  - Useful only as the trigger layer, not as the runtime.
- **(b) MCP server with a deterministic runtime.** Now proven viable for sandboxed per-role `codex exec` workers with SSO (E1). Constraints:
  - It must be async (start/status/result) or carry a large `tool_timeout_sec`, since progress does not help (F4).
  - Forward only env-based credentials (C8).
  - Set `features.memories=false` in children's homes.
  - It escapes every nested-sandbox problem (07 C16) and the read-only `~/.codex` problem (05 L705-708), because the server is outside the sandbox.
- **(c) Code-mode scripts.** Strengthened:
  - plaintext, host-authored prompts (C3);
  - per-agent `model`/`reasoning_effort` that works across models (C1, C2);
  - low parent overhead (06 exp18).
  - Remaining risks: bootstrap compliance (G2), exec-only evidence (G1), the shared host OOM, in-memory state and FINAL_ANSWER injection (G5).
  - Must set `subagent_developer_instructions` to keep the mode text out of children (F1).
- **(d) External driver CLI.** Still the most robust for unattended or CI runs: crash isolation, `--output-schema`, real per-process sandboxes. It is not a "mode" inside the TUI. Results return via `codex queue` with no `-c` overrides (05 §4.3).
- **(e) Hybrid.** The evidence now favours this:
  - a standing-mode trigger (hooks + skill) inside the TUI;
  - execution either as a code-mode JS runtime (fast and in-session; cross-model OK), or through an MCP/app-server driver for heavy, sandbox-varied or long jobs.
  - Shared pieces: journal files, schema validation in the runtime, file-based outputs.
  [inferred]
- **Standing-mode mechanism.**
  - `developer_instructions` and profiles reach children and also cost daemon attachment (TL;DR bullet 6). Profiles are a poor TUI standing mode unless the daemon path is not needed.
  - Hooks:
    - `SessionStart` (startup, resume, compact) re-injects the full reminder and survives compaction (F3).
    - `UserPromptSubmit` can carry a sparse per-turn reminder; it is root-only, which is desirable.
    - `SubagentStart` can carry child-specific text.
    - Hooks must ignore the memory-consolidation agent: `transcript_path == null` / its cwd ends `memories_v2` (F1).
  - The goal trick does not work in exec (C9). CC's own mode is a reminder plus an auto-loaded skill, which hooks can replicate. [verified-experiment + inferred]

---

## 6. Open questions

1. Does a code-mode cell started in the TUI survive the turn boundary, and does the TUI render nested collab items? (G1)
2. Under realistic prompts, what fraction of turns emit the bootstrap verbatim, with a catalog `exec` description override vs a skill instruction? (G2)
3. Does `subagent_developer_instructions` + `subagent_usage_hint_text` reliably prevent grandchild fan-out in code mode? (G9)
4. How does the parent's context grow with N FINAL_ANSWERs at N = 10/30/50? Is a "final answer = file path only" convention followed? (G5)
5. Does an MCP tool with `tool_timeout_sec = 3600` behave in the daemon-attached 0.167.2 TUI, including interrupt propagation? (G4, G6)
6. Can codex-ultra install trusted hooks (computed hashes) into the user's real home without breaking agentmemory's hooks? (G7)
7. Does the `SessionStart{source:"resume"}` path re-inject too (source exists at `session.rs:2049`; not run)?

---

## Appendix: artifacts
- Scripts: `/tmp/cxu-scratch-critic/scripts/{run.sh,e2.js,hook.py,hook_e3.py,mcp_e1.py}`
- E1: `/tmp/cxu-scratch-critic/{e1.jsonl,e1b.jsonl,mcp_e1.log}`
- E2: `/tmp/cxu-scratch-critic/{e2.jsonl,hook-events.log,trace-e2/}`
- E3: `/tmp/cxu-scratch-critic/{e3.jsonl,e3b.jsonl,hook-events-e3.log,trace-e3b/}`
