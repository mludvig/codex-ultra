# 06: Codex "code mode" (`exec` / `wait` V8 tool)

Scope covers:
- Features: `code_mode`, `code_mode_host`, `code_mode_only`, `code_mode_tool_search`, `code_mode_interrupt`, `code_mode_host_grpc`.
- Crates: `code-mode`, `code-mode-host`, `code-mode-protocol`, `code-mode-runtime`, `v8-poc`.
- The removed `js_repl`.

Environment:
- codex-cli 0.167.1 (standalone package `~/.codex/packages/standalone/releases/0.167.1-x86_64-unknown-linux-musl`).
- Model `global.openai.gpt-6.1-sol` on provider `amazon-bedrock-runtime`, running on Linux (WSL2).
- Source is at `/tmp/cxu-src/codex/codex-rs` (read-only). All source paths below are relative to it.

Experiment harness: every run used a scratch home and a scratch workspace.

```bash
cd /tmp/cxu-scratch-codemode/ws
CODEX_HOME=/tmp/cxu-scratch-codemode/codexhome \
CODEX_ROLLOUT_TRACE_ROOT=/tmp/cxu-scratch-codemode/traceNN \
timeout 300 codex exec --skip-git-repo-check -s read-only --json --enable code_mode \
  -c suppress_unstable_features_warning=true \
  [-c features.multi_agent_v2.non_code_mode_only=false] \
  "$(cat ../pNN.txt)" </dev/null > ../expNN.jsonl 2> ../expNN.err
```

- **Home:** `CODEX_HOME=/tmp/cxu-scratch-codemode/codexhome` is a copy of `~/.codex/config.toml` with all `[mcp_servers.*]`/`[hooks.*]` tables removed and no `hooks.json`.
- **Workspace:** cwd `/tmp/cxu-scratch-codemode/ws`.
- **Prompts:** `pNN.txt` is "This is a tooling test. Call the `exec` tool exactly once, passing the following JavaScript source VERBATIM ..." followed by `jsNN.js`.
- **Traces:** rollout trace bundles in `traceNN/` capture the raw model requests (tool specs and descriptions) and per-tool-call timings.
- **Artefacts:** all of them (`exp*.jsonl`, `js*.js`, `trace*`) stay in `/tmp/cxu-scratch-codemode/`.

---

## 1. TL;DR

- **What it is:**
  - Code mode replaces (or adds to) direct tools with one freeform tool, `exec`. `exec` runs raw JavaScript as an async ES module in a fresh V8 isolate.
  - The isolate runs in a separate `codex-code-mode-host` process. One host process serves all threads of a codex process.
  - Every other enabled tool is callable from JS as `await tools.<name>(args)`. A second tool, `wait`, resumes or terminates cells that yielded. [verified-experiment]
- **Enabling it:**
  - Three ways:
    - `--enable code_mode` (or `features.code_mode=true`)
    - `--enable code_mode_only`
    - a model catalog entry with `"tool_mode": "code_mode"`, set via `-c model_catalog_json=...`
  - All of them need the host binary, and `code_mode_host` is **Stable, on by default**.
  - `code_mode` and `code_mode_only` are **UnderDevelopment, off by default**. Without the catalog route, every turn shows a warning that the model "does not advertise Code Mode support". The catalog route removes that warning and lets you replace the `exec` description. [verified-experiment]
- **Agent spawning from code works, including `await` + `Promise.all`:**
  - Requires `-c features.multi_agent_v2.non_code_mode_only=false`. By default collab tools are direct-only, hidden from code.
  - Multi-agent v2 itself is switched on by the **model catalog** (`multi_agent_version: "v2"` on every Bedrock `gpt-6*`/`gpt-5.6-sol`/`-terra` entry; `gpt-5.6-luna` is `v1`), not by the `multi_agent_v2` feature flag, which is Stable but **off** by default (`codex features list`). [verified-experiment + verified-source `core/src/config/mod.rs:1707-1714`; added by verification pass]
  - 3 parallel `collaboration__spawn_agent` calls returned in 67 ms. The 3 children ran inference concurrently, and all results came back through `list_agents` in about 4.7 s. [verified-experiment]
  - **The stock prompt contradicts the override.** With `non_code_mode_only=false` the root developer message still says "collaboration tools cannot be called from inside `functions.exec` ... they are intentionally absent from the `functions.exec` `tools.*` namespace". It also adds `<multi_agent_mode>... Do not spawn sub-agents unless the user or applicable AGENTS.md/skill instructions explicitly ask ...`. Both texts are replaceable via `features.multi_agent_v2.root_agent_usage_hint_text` and `features.multi_agent_v2.multi_agent_mode_hint_text`. [verified-experiment v2-spawn, v7-followup; added by verification pass]
  - **Child results are pushed into the parent's context.** Each child's final answer arrives in the parent's next model request as an `agent_message` item ("Message Type: FINAL_ANSWER ... Payload: ..."), whether or not the JS read it via `list_agents`. [verified-experiment; added by verification pass]
- **Callable from code:**
  - `exec_command`/`write_stdin` (shell), `apply_patch`, `view_image`, the goal tools, `clock__*`, `mcp__<server>__<tool>`, and (with the override) all 6 `collaboration__*` tools. The MCP resource tools exist only when an MCP server is configured or under `code_mode_only` (`core/src/tools/spec_plan.rs:1278-1280`). Children get code mode too.
  - Nested calls go through the normal registry: same sandbox, same approvals (auto-review guardian), and `PreToolUse`/`PostToolUse` hooks fire. A `PreToolUse` deny on a nested call rejects the JS promise with `Command blocked by PreToolUse hook: <reason>`. [verified-experiment]
  - **Undocumented globals:** `as_settled(promises)` (an async iterator yielding `{index, status, value|reason}` as each promise settles) and `stream_settled(promises, emit)` are installed in every cell (`code-mode-runtime/src/runtime/settled.js`) but are not mentioned in the `exec` description. [verified-experiment + verified-source; added by verification pass]
- **Concurrency is real, but tool locks serialize it:**
  - 3x `sleep 3` shell calls took 3.1 s.
  - MCP calls ran in parallel only when the server declares `supports_parallel_tool_calls=true` or the tool is `readOnlyHint` (17.0 s serial vs 3.0 s parallel).
  - Agent fan-out is capped by `multi_agent_v2.max_concurrent_threads_per_session` (default 4 including root, so **3 children**). Extra spawns reject with a catchable `collab spawn failed: agent thread limit reached`. Setting it to 9 allowed 8 parallel children. [verified-experiment]
  - **Exclusive tools block the whole cell.** Every tool that is not parallel-safe takes an exclusive lock on the step's tool runtime. That covers `spawn_agent`, `wait_agent`, `followup_task`, `send_message`, `interrupt_agent` and `apply_patch`. An `apply_patch` issued while a 6 s `exec_command` was running waited 5.6 s for it. An in-flight `wait_agent` (10 s timeout) delayed a concurrent `exec_command` by 9.8 s and `list_agents` by 9.6 s. **Never call `wait_agent` from a cell; poll `list_agents`.** [verified-experiment v6-locks; added by verification pass]
- **Runtime limits:**
  - **Yield:** the default yield is 30 s, overridable per cell with a first-line pragma `// @exec: {"yield_time_ms": N, "max_output_tokens": N}`. There is no upper clamp: a 150 s cell completed in a single `exec` call.
  - **Output:** the default output budget is 10 000 tokens.
  - **Memory:** no *explicit* V8 heap cap is configured, but V8's default heap limit still applies. Exhausting it **crashes the shared host process**. An allocation loop died at about 1.46 GB RSS, and `exec` returned `code-mode host exited with status signal: 5 (SIGTRAP) (core dumped)`. The next `exec` spawned a fresh host. Every cell and every `store()` value in that codex process is lost. [verified-experiment v8-oom; corrected by verification pass]
  - **Not available:** Node, `console`, `import`, `structuredClone`, `TextEncoder`, `URL`, `fetch`, `process`, `require`. `eval`, `new Function`, `Date.now` and `Math.random` all work. [verified-experiment/-source]
- **Persistence:**
  - Top-level bindings die with each cell.
  - `store(k, v)`/`load(k)` persist across cells of the same thread, in memory only (in the host process). They are **not** shared with child threads: the child saw `undefined` for a key the parent had committed. Writes commit only when a cell completes, and are dropped on terminate.
  - Nothing survives the codex process: SIGINT killed the host and the in-flight cell, and its later side effect never happened.
  - With `code_mode_interrupt` (Stable, on), a turn interrupt terminates active cells. [verified-experiment/-source]
- **Custom hosts:**
  - **Discovery:** the host is found only by file location (`codex-resources/codex-code-mode-host`, else next to the `codex` executable). No config or env override exists.
  - **Proxy test:** a proxy binary placed next to a copied `codex` was launched with no args (stdio protocol) or with `--listen grpc+stdio://` when `code_mode_host_grpc` is on.
  - **Protocol:** a full gRPC protocol is defined (`codex.code_mode.v1.CodeModeHost`).
  - **Missing host:** `code_mode` falls back to direct tools; `code_mode_only` or `disable_in_process_fallback` fails closed. [verified-experiment]
- **`js_repl` is gone:** `js_repl` and `js_repl_tools_only` are `Stage::Removed`, and their config keys are silently ignored. `v8-poc` is an empty placeholder crate. [verified-source]
- **Feasibility verdict: YES, with caveats.**
  - A Claude-style runtime (`agent()`, `parallel`, `pipeline`, schema-validated results) runs natively inside one `exec` cell. I built and ran one end to end: a 4-item, 2-stage pipeline plus a `parallel` with a deliberate failure (which became `null`). It finished in 15.7 s, all in one `exec` call. [verified-experiment]
  - **Gaps codex-ultra must fill itself:**
    - schema enforcement (JSON.parse plus a retry)
    - determinism (no Date or Math.random shim)
    - resume/journal (no durable state)
    - getting the model to emit the bootstrap
    - fan-out limits
    - running on under-development flags
    - overriding the stock multi-agent prompt text that forbids exactly this usage
    - parent-context growth from auto-injected child FINAL_ANSWER messages
    - heap exhaustion in any cell taking down every cell in the process

---

## 2. Detailed findings

### 2.1 Architecture

- **Tool shape:**
  - `exec` is a *custom/freeform* tool with a Lark grammar (`core/src/tools/code_mode/execute_spec.rs`): `start: pragma_source | plain_source`, `PRAGMA_LINE: /[ \t]*\/\/ @exec:[^\r\n]*/`.
  - The model sends raw JS, not JSON. `wait` is a normal function tool (`core/src/tools/code_mode/wait_spec.rs`). [verified-source]
- **Execution and nested calls:**
  - Cells run in a V8 isolate inside the separate process `codex-code-mode-host`.
  - Core talks to the host over stdio framing or gRPC. Nested tool calls flow back from host to core and are executed by core. [verified-source: `code-mode-protocol/src/grpc/codex.code_mode.v1.proto`]
  - **Proto services:**
    - `service CodeModeHost { GetProcessMetrics; OpenSession (stream SessionEvent); CloseSession; SubscribeToToolCalls; CompleteToolCall; AcknowledgeNotification; Execute (stream ExecuteEvent); Wait; YieldObservation; CancelWait; Terminate }`
    - Core is the gRPC client. The host pushes tool calls via `SubscribeToToolCalls`, and core answers with `CompleteToolCall`.
- **One host per codex process, one session per thread:**
  - Experiment exp09: a parent plus 2 spawned children all called `exec`. A logging proxy host (`altbin2/codex-code-mode-host`) recorded **one** host spawn for the whole tree: `12:28:29.436561740 pid=124871 argv: /tmp/cxu-scratch-codemode/altbin2/codex-code-mode-host`. [verified-experiment]
  - Host limits (`code-mode-host/src/lib.rs:64-65`): `MAX_IN_FLIGHT_REQUESTS: usize = 256`, `MAX_ACTIVE_CELLS: usize = 128`. [verified-source]
- **Nested-call dispatch:**
  - `core/src/tools/code_mode/mod.rs:338-420` `submit_nested_tool` calls `tool_runtime.handle_tool_call_with_source(... ToolCallSource::CodeMode{cell_id, runtime_tool_call_id} ...)`. That is the same registry, sandbox, approval and hook path as direct calls (`core/src/tools/registry.rs:855` `apply_pre_tool_use`).
  - Recursion is blocked: `mod.rs:376` `Err(format!("{PUBLIC_TOOL_NAME} cannot invoke itself"))`. [verified-source]
- **Dispatch worker:**
  - `core/src/tools/code_mode/delegate.rs:118-248` `start_turn_worker` `tokio::spawn`s each `InvokeTool`, so nested calls are concurrent subject to the parallel lock (§2.7).
  - The worker is created per sampling step (`code_mode/mod.rs:225`, called from `core/src/session/turn.rs:1825`). [verified-source]

### 2.2 Feature flags and stability (`features/src/lib.rs`)

| key | line | stage | default | meaning |
|---|---|---|---|---|
| `code_mode` | 1264 | UnderDevelopment | false | add `exec`/`wait`; direct tools stay visible |
| `code_mode_tool_search` | 1270 | UnderDevelopment | false | nest `tool_search` inside code mode |
| `code_mode_buffered_exec` | 1276 | Removed | false | n/a |
| `code_mode_host` | 1282 | **Stable** | **true** | out-of-process host |
| `code_mode_host_grpc` | 1288 | UnderDevelopment | false | gRPC over stdio to the host |
| `code_mode_host_output_truncation` | 1294 | UnderDevelopment | false | host-side output truncation |
| `code_mode_prewarm` | 1300 | UnderDevelopment | false | n/a |
| `code_mode_interrupt` | 1306 | **Stable** | **true** | "Terminate active code mode cells when their turn is interrupted." |
| `code_mode_tool_description_first` | 1312 | Removed | false | n/a |
| `code_mode_only` | 1330 | UnderDevelopment | false | "Restrict model-visible tools to code mode entrypoints (`exec`, `wait`)." |
| `code_mode_only_strict_3p_tools` | 1336 | UnderDevelopment | false | n/a |
| `js_repl` / `js_repl_tools_only` | 1234 / 1342 | **Removed** | false | "Removed compatibility flag for the deleted JavaScript REPL feature." (line 500); legacy keys skipped at 733-738 |

- `normalize_dependencies` (line 829) makes `code_mode_only` imply `code_mode`. [verified-source]

Config tables (`features/src/feature_configs.rs:38-83`):
- `[features.code_mode]` takes `enabled`, `default_exec_yield_time_ms`, `experimental_show_cell_overhead`, `tool_input_schema_max_bytes`, `excluded_tool_namespaces` and `direct_only_tool_namespaces`.
- `[features.code_mode_host]` takes `enabled` and `disable_in_process_fallback`.
- `disable_in_process_fallback` is read **only** when `code_mode_host` is given in table form (`core/src/config/mod.rs:2838-2870`). A boolean `--disable code_mode_host` overrides it. [verified-source + verified-experiment: `--disable code_mode_host -c features.code_mode_host.disable_in_process_fallback=true` still fell back]

### 2.3 Enabling, tool-mode resolution, fallback

`core/src/tools/mod.rs:66-88` (verbatim logic):
```rust
model_info.tool_mode.unwrap_or_else(|| {
    if ...enabled(Feature::CodeModeOnly) { ToolMode::CodeModeOnly }
    else if ...enabled(Feature::CodeMode) { ToolMode::CodeMode }
    else { ToolMode::Direct } })
// effective: falls back to Direct only if !code_mode_available && requested == CodeMode && !disable_in_process_fallback
```
- The model catalog's `tool_mode` takes precedence over features. `CodeModeOnly` never falls back. [verified-source]

Host discovery (`install-context/src/lib.rs:175-205`):
1. `codex-resources/codex-code-mode-host` in a package layout or standalone resources dir.
2. Else `<bin_dir | standalone release_dir | dir(current_exe)>/codex-code-mode-host`.
3. There is no env or config override. [verified-source]
- The provider is chosen in `core/src/thread_manager.rs:681-690`: a process provider if `CodeModeHost || disable_in_process_fallback`, else a disabled provider.
- `thread_manager.rs:796-820` chooses gRPC vs stdio. The host is always a child process that core spawns; there is no option to connect to an already-running or remote host. [verified-source]

Experiments (same harness, prompt "list ALL_TOOLS names"):

| run | flags | observed |
|---|---|---|
| exp02/05 | `--enable code_mode` | warning: `Code Mode is enabled in configuration, but model \`global.openai.gpt-6.1-sol\` does not advertise Code Mode support. This may degrade model performance. Disable \`features.code_mode\` and \`features.code_mode_only\`, or select a model whose metadata enables Code Mode.` (source `core/src/session/code_mode_warning.rs:21`); exec works |
| nohost | `--enable code_mode --disable code_mode_host` | `Code Mode is unavailable because code-mode host is disabled. Falling back to direct tools; enable \`features.code_mode_host\` and install \`codex-code-mode-host\`.` and the model has no `exec` |
| alt_cm | `altbin/codex` (copied binary, no host beside it) + `--enable code_mode` | `Code Mode is unavailable because failed to spawn code-mode host /tmp/cxu-scratch-codemode/altbin/codex-code-mode-host: host executable was not found. Falling back to direct tools; ...` |
| alt_cm_failclosed | altbin + `-c features.code_mode_host.enabled=true -c features.code_mode_host.disable_in_process_fallback=true` | `... Code mode will fail closed; ...`; `exec`/`wait` still advertised; calling exec gives `failed to spawn code-mode host ...: No such file or directory (os error 2)` |
| alt_cmo | altbin + `--enable code_mode_only` | fails closed the same way |
| grpc / exp21 | `--enable code_mode_host_grpc` (via proxy) | works: `grpc-ok 8`; proxy log `argv: .../altbin2/codex-code-mode-host --listen grpc+stdio://` |
| exp20 | **no feature flag**, `-c model_catalog_json='"/tmp/cxu-scratch-codemode/catalog_cm.json"'` | exec works, **no warning** (stderr has 0 "code mode" lines; the JSON stream has no warning item) |

**exp20 (catalog route) in detail:**
- **Building the catalog:** `codex debug models > catalog_orig.json`, then a `python3 -I` patch set `tool_mode: "code_mode"` on `global.openai.gpt-6.1-sol`. The same patch set `model_messages.tools.code_mode.exec.description = "CXU-CUSTOM-EXEC-DESC. Run JavaScript in V8. yield default {{ default_exec_yield_time_ms }} ms. A workflow runtime is available: see .cxu/runtime.js."`.
- **Result:** the trace's request shows the `exec` description became exactly:
  ```
  CXU-CUSTOM-EXEC-DESC. Run JavaScript in V8. yield default 30000 ms. A workflow runtime is available: see .cxu/runtime.js.

  Some deferred nested tools may be omitted from this description. ...
  Tool availability can change between calls.
  ```
  So the template variable was substituted and core still appended its deferred-tools guidance.
- **Model-visible tools:** `exec, wait, exec_command, write_stdin, request_user_input, request_user_input_async, clock, apply_patch, view_image, collaboration, get_goal, create_goal, update_goal`.
- **Schema:** `protocol/src/openai_models.rs:779-797` `CodeModeToolMessages {exec, wait, deferred_nested_tools_guidance, mcp_typescript_preamble}`, plus `ModelInfo.tool_mode` (506). [verified-experiment]
- **Why the warning disappears:** the warning is suppressed when `model_info.tool_mode.is_some()` (`code_mode_warning.rs:12-16`). [verified-source]

### 2.4 Tool surface (from rollout trace request payloads)

**`exec` description.** Captured from exp05/exp08 trace payloads; quoted verbatim, saved as `/tmp/cxu-scratch-codemode/exec_desc_codemodeonly.txt`:
```
Run JavaScript code to orchestrate/compose tool calls
- Evaluates the provided JavaScript code in a fresh V8 isolate as an async module.
- All nested tools are available on the global `tools` object, for example `await tools.exec_command(...)`. Tool names are exposed as normalized JavaScript identifiers, for example `await tools.mcp__ologs__get_profile(...)`.
- Nested tool methods take either a string or an object as their input argument.
- Nested tools return either an object or a string, based on the description.
- Runs raw JavaScript -- no Node, no file system, no network access, no console.
- Accepts raw JavaScript source text, not JSON, quoted strings, or markdown code fences.
- You may optionally start the tool input with a first-line pragma like `// @exec: {"yield_time_ms": 10000, "max_output_tokens": 1000}`.
- `yield_time_ms` asks `exec` to yield early if the script is still running. Defaults to 30000 ms.
- `max_output_tokens` sets the token budget for direct `exec` results. Defaults to 10000 tokens.
- When the JS code is fully evaluated, the isolate's lifetime ends and unawaited promises are silently discarded.

- Global helpers:
- `exit()`: Immediately ends the current script successfully (like an early return from the top level).
- `text(value: ...)`: Appends a text item. Non-string values are stringified with `JSON.stringify(...)` when possible.
- `image(...)`, `audio(...)`, `generatedImage(...)`: ...
- `store(key: string, value: any)`: stores a serializable value under a string key for later `exec` calls in the same session.
- `load(key: string)`: returns the stored value for a string key, or `undefined` if it is missing.
- `notify(value: ...)`: immediately injects an extra `custom_tool_call_output` for the current `exec` call. Values are stringified like `text(...)`.
- `setTimeout(callback: () => void, delayMs?: number)`: schedules a callback to run later and returns a timeout id. Pending timeouts do not keep `exec` alive by themselves; await an explicit promise if you need to wait for one.
- `clearTimeout(timeoutId?: number)`: cancels a timeout created by `setTimeout`.
- `ALL_TOOLS`: metadata for the enabled nested tools as `{ name, description }` entries.
- `yield_control()`: yields the accumulated output to the model immediately while the script keeps running.

Some deferred nested tools may be omitted from this description. They are still available on the global `tools` object and listed in `ALL_TOOLS`.
To find one, filter `ALL_TOOLS` by `name` and `description`.

Tool availability can change between calls.
```
(The image/audio lines are abbreviated here; they are verbatim in the file.)
- **Actual globals vs the description** (verification run v1-cm, `Object.getOwnPropertyNames(globalThis)` minus names starting with an uppercase letter): after the standard functions (`parseFloat` ... `eval, isFinite, isNaN`), the list continued `tools, ALL_TOOLS, clearTimeout, setTimeout, text, image, audio, generatedImage, store, load, notify, yield_control, exit, as_settled, stream_settled`. `as_settled` and `stream_settled` are **not documented** in the description. They come from `code-mode-runtime/src/runtime/settled.js`, installed via `include_str!` in `globals.rs:53`. `as_settled(arrayOrMap)` is an async iterator of `{index, status: "fulfilled"|"rejected", value|reason}` in settlement order. The verification run used it to collect 4 spawns, including one rejection. [verified-experiment + verified-source; added by verification pass]
- **`code_mode` (non-only):** each direct tool's description gets an `exec tool declaration:` TypeScript block, e.g. `declare const tools: { collaboration__spawn_agent(args: {...}): Promise<{task_name: string}>; };`.
- **`code_mode_only`:** the declarations move into the `exec` description, which grew to 19 783 chars and included a "Shared MCP Types:" TS preamble and `## clock` / `## collaboration` sections. [verified-experiment]
- **Pragma:** only `yield_time_ms` and `max_output_tokens` are accepted. Other keys fail with "exec pragma only supports `yield_time_ms` and `max_output_tokens`; got `{key}`", and a bare pragma fails with "exec pragma must be followed by JavaScript source on subsequent lines" (`code-mode-protocol/src/description.rs:178-228`). [verified-source]

**`wait` schema** (trace):
- `{cell_id: string (required), yield_time_ms?: number, max_tokens?: number, terminate?: boolean}`, with `additionalProperties: false`.
- Description: "Waits on a yielded `exec` cell and returns new output or completion. - Use `wait` only after `exec` returns `Script running with cell ID ...`. ... Defaults to 10000 ms ... Defaults to 10000 tokens ... `terminate: true` stops the running cell". [verified-experiment]

**Cell status strings** (`code_mode/mod.rs:312-325`), seen live:
- `Script running with cell ID {id}\nWall time N seconds\nOutput:\n...`
- `Script completed ...`
- `Script terminated ...`
- `Script failed ...` [verified-experiment]

**Model-visible tools by mode** (exp08, exp_cmo_default):
- **Under `code_mode_only`:** the model sees only `exec` (custom), `wait`, `request_user_input`, `request_user_input_async`, and `clock` [sleep]. **Without the collab override, the `collaboration` namespace also stays a direct model tool.** Verification run v10-cmo (`--enable code_mode_only`, no override) captured the request tools `exec(custom), wait, request_user_input, request_user_input_async, clock(namespace), collaboration(namespace)`, and the `exec` description was 14 027 chars. [verified-experiment; corrected by verification pass]
- **With the collab override, `ALL_TOOLS` is** (exp08): `apply_patch, clock__curr_time, collaboration__followup_task, collaboration__interrupt_agent, collaboration__list_agents, collaboration__send_message, collaboration__spawn_agent, collaboration__wait_agent, create_goal, exec_command, get_goal, list_mcp_resource_templates, list_mcp_resources, read_mcp_resource, update_goal, view_image, write_stdin`.
  - The three MCP resource tools appear only when an MCP server is configured or the mode is `code_mode_only` (`spec_plan.rs:1278-1280`). Under `--enable code_mode` with no MCP servers, the verification run's list was the same minus those three. [verified-experiment v2-spawn + verified-source; added by verification pass]
- **Without the override:** there are no collab tools in `ALL_TOOLS`. They stay *direct* model tools (`DirectModelOnly`, `core/src/config/mod.rs:1433` `non_code_mode_only: true`). [verified-experiment]

**`code_mode_tool_search`** (exp_ts) was a no-op here. `ALL_TOOLS` had no `tool_search` because Bedrock catalog models have `supports_search_tool=false` and there were no deferred tools (`core/src/tools/spec_plan.rs:395-420`, `985-1005`). [verified-experiment + verified-source]

### 2.5 Runtime semantics (exp07, exp16, exp17)

Each `jsNN.js` was passed verbatim through `exec`.

- **Yield and resume** (cell 1, `// @exec: {"yield_time_ms": 2000}`, prints then sleeps 6 s):
  - The first call returned `Script running with cell ID 1\nWall time 2.0 seconds\nOutput:\nA1 before sleep`.
  - `notify('NOTIFY-from-A')` arrived as a separate output item.
  - `wait` then returned `Script completed\nWall time 1.1 seconds\nOutput:\nA2 after 6s sleepSHELL {...}`.
  - `text()` concatenates items without newlines. [verified-experiment]
- **Nested shell inherits the turn sandbox and cwd:** the nested `exec_command` output was `hi-from-shell\n/tmp/cxu-scratch-codemode/ws\ntouch: cannot touch '/tmp/cxu-scratch-codemode/ro-test-file': Read-only file system\ntouch_exit=1`. [verified-experiment]
- **Cell 2** output: `B load={"a":1} B typeof r=undefined B import err: unsupported import in exec B patch: {} B bigarray ok len=5000000`. This shows:
  - `store`/`load` persist across cells.
  - `const` bindings do not.
  - Dynamic `import` is rejected (`code-mode-runtime` module loader).
  - `tools.apply_patch(<patch string>)` returns `{}`.
  - A 5 000 000-element array is fine. [verified-experiment]
- **Approvals apply:** `apply_patch` under `-s read-only` *did* create `ws/cm_test.txt`. The scratch home uses `approvals_reviewer="auto_review"`, and the trace shows a side inference (guardian) during the patch, which approved it. Nested calls are reviewed like direct ones. [verified-experiment; the guardian attribution is inferred from the trace]
- **`exit()` and unawaited promises** (cell 3): `exit()` gave `Script completed ... C1`; the `text('C2')` after it never ran. An unawaited `exec_command` got `tool_call_started` in the trace and never ended, so it was discarded. [verified-experiment]
- **Terminating a busy loop** (cell 4, `while(true){}` with yield 1500):
  - The call returned `Script running with cell ID 4\nWall time 1.5 seconds\nOutput:\nD1 busy loop start`.
  - `wait {cell_id:"4", terminate:true}` gave `Script terminated\nWall time 0.0 seconds`.
  - V8 `terminate_execution` interrupts CPU-bound code (`code-mode-runtime/src/cell_actor/mod.rs:585`). [verified-experiment]
- **Long cells** (exp16): `// @exec: {"yield_time_ms": 600000}`, then `await` a 150 s `setTimeout` promise, then `exec_command`. Result: `Script completed\nWall time 150.2 seconds\nOutput:\nafter-150s elapsed=150186ms`.
  - That is one `exec` call with no clamp on `yield_time_ms`. The default comes from `DEFAULT_CODE_MODE_EXEC_YIELD_TIME_MS: u64 = 30_000` (`core/src/config/mod.rs:1220`) and can be overridden with `features.code_mode.default_exec_yield_time_ms`. [verified-experiment + verified-source]
- **JS environment** (exp17) output: `Script failed\nWall time 0.0 seconds\nOutput:\neval=2 fn=3 rnd=number sc=undefined te=undefined url=undefined BADARGS REJECT failed to parse function arguments: missing field \`cmd\` at line 1 column 2Script error:\nError: boom-uncaught\n    at exec_main.mjs:4:7`. This shows:
  - `eval`, `new Function` and `Math.random` exist.
  - `structuredClone`, `TextEncoder` and `URL` are absent.
  - Bad nested-tool args reject the promise, which is catchable.
  - An uncaught throw gives `Script failed` and keeps the accumulated output. [verified-experiment]
  - Argument shape is checked in `code_mode/mod.rs:424-464`: function tools need a JSON object ("tool `{name}` expects a JSON object for arguments"), and freeform tools need a string. [verified-source]
- **Memory:** `Isolate::new(v8::CreateParams::default())` (`code-mode-runtime/src/runtime/mod.rs:191`) with `max_heap_size_bytes: None` (`service.rs:67`). No *explicit* heap cap is configured. [verified-source]
  - **Correction (verification run v8-oom):** V8's default heap limit still applies, and hitting it is fatal to the shared host.
    - Cell 1 pushed `new Array(1e6).fill(x)` up to 2000 times. The scratch host's RSS climbed to 1 460 180 kB, then the process died. The `exec` result was `code-mode host exited with status signal: 5 (SIGTRAP) (core dumped)`, and core logged `ERROR codex_core::tools::router: error=code-mode host exited with status signal: 5 (SIGTRAP) (core dumped)`.
    - The next `exec` in the same turn ran on a new host pid and returned `alive-after: object`.
    - Because one host serves every thread of the codex process, one runaway cell kills every in-flight cell, parent and child alike. It also drops all `store()` values, which live in the host's `SessionRuntime.stored_values` (`code-mode-runtime/src/session_runtime/mod.rs:48`; loss of other threads' cells is [inferred] from the single-host design).
    - For contrast, the separate UI engine sets a 64 MB cap with the comment "V8 heap exhaustion is fatal to the shared helper" (`code-mode-runtime/src/ui/engine.rs:23-25`).
- **Store semantics:**
  - `session_runtime/mod.rs:163-190` snapshots `stored_values` at cell start. `:286-305` `commit_completion` merges writes only when a cell completes; terminate and cancel drop them.
  - The test is named `stored_values_are_shared_between_cells_but_not_sessions`. [verified-source]
  - exp09: children reported `load=undefined`. That is consistent with per-session stores, but not conclusive, because the parent's cell had not completed. [verified-experiment, partial]
  - **Settled by verification run v9-store.** Parent cell 1 ran `store("shared","from-parent")` and completed. Parent cell 2 printed `parent-load="from-parent"`, then spawned `/root/s1`. The child's trace shows its own `exec` call `text('child-load=' + JSON.stringify(load('shared')))` returning `child-load=undefined`. **Stores are per thread; children do not see the parent's store.** [verified-experiment]
  - Verification run v3 also confirmed the commit rules: a concurrent cell saw `B load k1=undefined` while the writer was still running, and saw `"v1"` after it completed. A cell terminated with `wait {terminate:true}` lost its `store("k2", ...)` (`E load k2=undefined`). [verified-experiment]

### 2.6 What is callable from code, and parity with direct calls

- **Shell:** `tools.exec_command({cmd, ...})` returns `{exit_code, output, ...}`. Parallel shell calls are covered in §2.7. [verified-experiment]
- **apply_patch:** takes a freeform string and returns `{}`. [verified-experiment]
- **MCP** (exp10/11):
  - Setup: `-c 'mcp_servers.cmtest.command="python3"' -c 'mcp_servers.cmtest.args=["-I","/tmp/cxu-scratch-codemode/mcp/server.py"]'`.
  - The tool appears in `ALL_TOOLS` as `mcp__cmtest__slow_echo`.
  - It returns `{"content":[{"type":"text","text":"echo:x1 slept=3.00"}],"structuredContent":{"echo":"x1"}}`. [verified-experiment]
- **Collaboration (multi-agent v2):** all 6 tools, with the override. Covered in §2.8.
- **Hooks** (exp13: `CODEX_HOME=codexhome_hooks`, my own `hooks.json`, `--dangerously-bypass-hook-trust`):
  - The hook log shows `PRE PreToolUse Bash {"command": "echo nested-shell-ok"}` and `POST PostToolUse Bash ...`. Payload keys: `cwd, hook_event_name, model, permission_mode, session_id, tool_input, tool_name, tool_use_id, transcript_path, turn_id`.
  - **No hook event fires for `exec` itself**, so a hook only sees the nested calls. [verified-experiment]
  - **Verification run v4-hooks** used my own `hooks.json` under a scratch `codexhome_hooks`, with `-s workspace-write --dangerously-bypass-hook-trust`. The hook denies any `tool_input` containing `BLOCKME`.
    - The cell printed `A="nested-ok\n"`, then `B-REJECT=Command blocked by PreToolUse hook: cxu-test hook denied BLOCKME. Command: echo BLOCKME`, then `P={}`.
    - The hook log shows Pre/Post for `Bash` (`echo nested-ok`), only Pre (denied) for `BLOCKME`, and Pre/Post for `apply_patch`. Every `tool_use_id` has the form `exec-<uuid>`, and there is no event with `tool_name` `exec` or `wait`.
    - So a **PreToolUse deny works on nested calls** and surfaces to JS as a rejected promise.
    - Source: `wait_handler.rs:233-249` returns `None` for both hook payloads, and `exec` is a Custom payload that gets the default `None`. [verified-experiment + verified-source; added by verification pass]
- **`--json` stream:**
  - Nested calls appear as their normal item types (`command_execution`, `file_change`, `collab_tool_call` for `wait_agent`).
  - There is **no item for `exec` itself**. The cell's output reaches the model, not the stream; the final agent message is the only stream carrier. [verified-experiment]
  - The verification pass counted item types in four runs:
    - `spawn_agent`, `list_agents` and `followup_task` called from a cell produce **no stream item at all** (v2-spawn, v7-followup). Only `wait_agent` appears, as `collab_tool_call` with `tool:"wait"` (v6-locks).
    - A nested shell call denied by a hook also produces no `command_execution` item (v4-hooks).
    - A UI cannot track fan-out from the `codex exec --json` stream. [verified-experiment; added by verification pass]

### 2.7 Concurrency of nested calls

- **Shell** (exp12): `Promise.all` of 3x `exec_command('sleep 3; echo doneN $(date +%s.%N)')` returned `["done1 21.552380982","done2 21.552330759","done3 21.551511666"] elapsed=3134ms`. [verified-experiment]
- **MCP, default server** (exp10): 3x 3 s calls returned `elapsed=17052ms`, serialized. (Strict serialization alone would give about 9 s. The extra ~8 s was not explained, possibly approval or guardian overhead per call [inferred]. exp11 also changed three variables at once: threaded server, `readOnlyHint`, and the server opt-in. So the "either condition suffices" rule rests on `handlers/mcp.rs:172-185` and its tests `mcp_read_only_hint_supports_parallel_calls_without_server_opt_in` / `mcp_parallel_calls_require_read_only_hint_or_server_opt_in` [verified-source], not on an isolated experiment.)
- **MCP, parallel-capable server** (exp11): with a threaded server, `readOnlyHint`, and `-c mcp_servers.cmtest.supports_parallel_tool_calls=true`, the same calls showed `start=91.86 end=94.86` for all three and `elapsed=3025ms`.
- **Mechanism:**
  - `core/src/tools/parallel.rs:286-296` takes a read lock for parallel-safe tools and a write lock otherwise.
  - `core/src/tools/handlers/mcp.rs:172-180` treats MCP as parallel if the server sets `supports_parallel_tool_calls` or the tool is read-only. [verified-experiment + verified-source]
- **Spawning:**
  - In trace06 the three `spawn_agent` tool calls ran back to back, about 20 ms each (5159 to 5225 ms).
  - The child turns then ran concurrently: they started at 5175/5194/5216 ms and ended at 7819/7944/7968 ms. Serial spawning costs only milliseconds. [verified-experiment; that spawn is exclusive-lock is inferred]
- **Exclusive-lock serialization: verified, with a major consequence** (verification run v6-locks, `-s workspace-write`, collab override).
  - `ToolExecutor::supports_parallel_tool_calls` defaults to `false` (`tools/src/tool_executor.rs:122`). Only a few handlers override it to `true`: `exec_command`, `write_stdin`, `list_agents`, `view_image`, the clock (`current_time.rs`), the three MCP resource tools, dynamic tools, `tool_search`, `get_context_remaining`, `list_available_plugins_to_install`, and MCP tools that are parallel-capable (`handlers/mcp.rs:172-185`). So `spawn_agent`, `wait_agent`, `followup_task`, `send_message`, `interrupt_agent` and `apply_patch` take the **write** lock (`parallel.rs:286-296`).
  - The lock lives in the per-sampling-step `ToolCallRuntime` that `start_turn_worker` creates (`delegate.rs:117-250`). It is therefore shared by every cell in that step.
  - Test A: `apply_patch` issued while a 6 s `exec_command` was in flight returned `patch latency while 6s shell in flight = 5590ms; total=6092ms`.
  - Test B: `wait_agent({timeout_ms:10000})` with no running children, plus a concurrent `exec_command("echo")` and `list_agents`, returned `wait_agent={"message":"Wait timed out.","timed_out":true} exec_command latency during wait_agent=9769ms list_agents latency=9616ms total=10070ms`.
  - **Consequence:** one `wait_agent` freezes every other nested call (shell, spawns, polls) for its full timeout. A long shell call likewise delays every spawn queued behind it. A runtime must poll `list_agents` (read lock) and never call `wait_agent` from a cell. [verified-experiment + verified-source]

### 2.8 Agent spawning from code: settled

Setup is the harness plus `-c features.multi_agent_v2.non_code_mode_only=false`.

**exp06** (`js06.js`, verbatim core):
```js
// @exec: {"yield_time_ms": 240000}
const spawned = await Promise.all(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Reply with exactly the text: hello from ' + n + ' -- do not call any tools.', fork_turns: 'none'})));
const w = await tools.collaboration__wait_agent({timeout_ms: 10000});
// then poll tools.collaboration__list_agents({}) until every child has agent_status.completed
```
Output:
```
SPAWNED [{"task_name":"/root/a1"},{"task_name":"/root/a2"},{"task_name":"/root/a3"}] at 67ms
WAIT_AGENT {"message":"Wait completed.","timed_out":false} at 2689ms
FINAL {"agents":[{"agent_name":"/root","agent_status":"running"},{"agent_name":"/root/a1","agent_status":{"completed":"hello from a1"}},...a2...,...a3...]} at 4708ms
Script completed
Wall time 4.7 seconds
```
[verified-experiment]

**Notes from the traces and the tool declarations:**
- **Results:** `wait_agent` "Does not return the content". Its `timeout_ms` defaults to 30000, minimum 10000, maximum 3600000. Child results are read from `list_agents` → `agent_status: {completed: string|null} | {errored: string} | "pending_init"|"running"|"interrupted"|"shutdown"|"not_found"`. [verified-experiment]
- **`spawn_agent` args:** `{task_name, message, fork_turns?: "all"|"none" (default all), model?, reasoning_effort?}`. It returns `{task_name}` (canonical, e.g. `/root/a1`). So per-agent model and effort overrides are available. [verified-experiment, from trace]
- **What children receive:** `Message Type: NEW_TASK\nTask name: /root/a1\nSender: /root\nPayload:\n...`. Child requests include `exec`/`wait` and the collab tools, so children can run code mode and spawn grandchildren. In exp09, children called `exec`: `child c1 sees 14 tools; load=undefined`. [verified-experiment]
- **Concurrency limit** (exp14, default config):
  - `WAVE1 [{"n":"b1","ok":{"task_name":"/root/b1"}},...b2,b3...,{"n":"b4","err":"collab spawn failed: agent thread limit reached"},{"n":"b5","err":"collab spawn failed: agent thread limit reached"}]`.
  - After b1-b3 completed, wave 2 (d1-d3) spawned fine.
  - **The final `list_agents` listed only `/root`, d1, d2 and d3. The completed b1-b3 had been evicted**, so results must be read soon after completion.
  - **Mechanism** (verification pass): this is the multi-agent v2 *residency* LRU, not a time-based eviction. `core/src/agent/control/residency.rs:1` describes the module as one that "unloads exact idle runtimes while preserving their state".
    - When a spawn needs a slot, `reserve_slot` (`:187`) calls `try_unload_one_resident` (`:225`). It walks the resident queue (oldest first) and unloads the first child that is not `PendingInit` and passes `is_unloadable` (`:323-329`: `Completed`/`Errored`/`Interrupted`).
    - If nothing can be unloaded, `reserve_slot` fails with `AgentLimitReached` (`:205`).
    - `list_agents` silently skips threads that `get_thread` cannot return (`core/src/agent/control.rs:427`), so unloaded children disappear from the list. The module comment says their state is preserved. Whether `followup_task` can reload one was not tested.
    - In short, eviction happens only under slot pressure, triggered by a new spawn. [verified-source; the exp14 observation matches]
  - Defaults: `DEFAULT_MULTI_AGENT_V2_MAX_CONCURRENT_THREADS_PER_SESSION = 4` (`core/src/config/mod.rs:261`), effective children = value − 1 (`:1716-1730`). [verified-experiment + verified-source]
  - Verification run v2-spawn re-ran this with `as_settled` over 4 spawns at the default limit: `{"i":0,"s":"fulfilled","v":{"task_name":"/root/q1"},"t":37}`, then q2 at 60 ms and q3 at 90 ms, then `{"i":3,"s":"rejected","v":"collab spawn failed: agent thread limit reached","t":94}`. `list_agents` polling showed all 3 completed at `t=9197`. [verified-experiment]
- **Raised limit** (exp15, `-c features.multi_agent_v2.max_concurrent_threads_per_session=9`): `SPAWN ["ok" x8] t=252 DONE ["ok e1",...,"ok e8"] t=3282`. [verified-experiment]
- **Other collab tools available from code:**
  - `followup_task {target, message}` triggers a new turn on an idle child, which could be used for schema-repair retries.
  - `interrupt_agent {target}` returns `{previous_status}`.
  - `send_message {target, message}` does not trigger a turn. [verified-experiment, from declarations; retry use is untested]
  - **`followup_task` on a completed child works** (verification run v7-followup).
    - After `spawn_agent f1` returned `first-f1` (`P1=... {"completed":"first-f1"} t=3060`), `tools.collaboration__followup_task({target:"/root/f1", message:"Now reply with exactly the text: second-f1 ..."})` returned `""`.
    - The next poll showed `{"completed":"second-f1"} t=6112`.
    - So a schema-repair retry on the same child (keeping its context) is feasible, as long as the child has not been unloaded by slot pressure. Follow-up on an *unloaded* child is untested. [verified-experiment]
- **Child FINAL_ANSWERs are injected into the parent's context** (verification pass).
  - In v2-spawn, the parent's next model request after the cell (trace payload `64.json`) contained one `agent_message` item per child, for example `{"type":"agent_message","author":"/root/q3","recipient":"/root","content":[{"type":"input_text","text":"Message Type: FINAL_ANSWER\nTask name: /root\nSender: /root/q3\nPayload:\npong-q3"}]}`.
  - In v7 the follow-up produced a second injected FINAL_ANSWER (`first-f1`, then `second-f1`).
  - The template is in `core/src/context/inter_agent_completion_message.rs:44`.
  - **Every child's full final answer therefore lands in the parent's context**, even though the JS already consumed it via `list_agents`. Parent input tokens grow with the total size of all child answers. [verified-experiment]
- **The stock multi-agent prompt contradicts the override** (verification pass).
  - With `non_code_mode_only=false`, the root developer message still contains `DEFAULT_MULTI_AGENT_V2_SHARED_USAGE_HINT_TEXT` (`prompts/src/multi_agent_instructions.rs:13`): "Note that collaboration tools cannot be called from inside `functions.exec`. ... since they are intentionally absent from the `functions.exec` `tools.*` namespace."
  - It also contains `<multi_agent_mode>Any earlier instruction enabling proactive multi-agent delegation no longer applies. Do not spawn sub-agents unless the user or applicable AGENTS.md/skill instructions explicitly ask ...`, plus "There are 4 available concurrency slots ...".
  - **Fix, verified in v7-followup:** `-c 'features.multi_agent_v2.root_agent_usage_hint_text="..."'` replaced the whole root role text, and the request then held only my text. `-c 'features.multi_agent_v2.multi_agent_mode_hint_text="..."'` produced `<multi_agent_mode>MODEHINT-OVERRIDE</multi_agent_mode>`. The request had 0 occurrences of "cannot be called from inside", "Do not spawn sub-agents" and "concurrency slots".
  - An empty string suppresses the root text entirely (`core/src/session/multi_agents.rs:47`). `subagent_usage_hint_text` is the child-side equivalent.
  - The built-in proactive mode is chosen only at `ReasoningEffort::Ultra` (`multi_agents.rs:96`). [verified-experiment + verified-source]
- **Children's toolset** (verification pass): the child request payloads in v2-spawn (`21.json`, `32.json`, `33.json`) list `exec, wait, exec_command, write_stdin, request_user_input, clock, apply_patch, view_image, collaboration, get_goal, create_goal, update_goal`. That is the parent's set minus `request_user_input_async`. [verified-experiment]

### 2.9 Interrupts, long runs, persistence across turns and process

- **SIGINT to `codex exec` mid-cell** (exp19, `/tmp/cxu-scratch-codemode/run19.sh`, `-s workspace-write`). The cell ran `sleep 3` → `touch early.txt` → `sleep 30` → `touch late.txt`.
  - `early.txt` appeared at 12:38:09, and SIGINT was sent at 12:38:12.
  - codex exited at once with code 1, and the host process (pid 134454) was gone immediately afterwards.
  - **`late.txt` never appeared** in the next 35 s.
  - The cell does not outlive the process, and there is no detach or resume. [verified-experiment]
  - **Reproduced by verification run v11-sigint** (`scripts/batch.sh`). The cell ran `sleep 3; touch early.txt`, then `sleep 25; touch late.txt`.
    - Log: `early seen 13:23:49.03`, `hosts before: 185913`, `SIGINT 13:23:52.04`, `codex exit=1 13:23:52.07`, `hosts after:` (empty), `sleeps after:` (empty; the nested `sleep 25` was gone too), `late exists after 35s: n`. [verified-experiment]
- **Turn interrupt (TUI Esc / app-server interrupt):** `core/src/tasks/mod.rs:976-1001` `handle_task_abort` calls `code_mode_service.interrupt_active_cells()` when `TurnAbortReason::Interrupted` and `Feature::CodeModeInterrupt` (Stable, on). That function `join_all`s a terminate on each cell (`code_mode/mod.rs:171`). [verified-source; not exercised because headless `exec` has no turn-interrupt path besides killing the process]
- **Cells across turns:**
  - The source says "A cell can outlive a turn; the broker records arrival before a dispatching turn is known." (`code_mode/mod.rs:360`).
  - The dispatch worker exists only during a sampling step, so nested calls from a yielded cell between turns would queue until the next step.
  - `notify` with no turn fails with `failed to inject exec notify message for cell {cell_id}: no active turn` (`delegate.rs:490`). [verified-source; queueing behaviour inferred]
- **Practical rule:** run the whole workflow inside one cell with a large `yield_time_ms`, as exp16 and exp18 did. Otherwise the model has to loop `wait`, and each `wait` costs a model round-trip. [verified-experiment]
  - The verification pass reconfirmed this: v7-followup (`// @exec: {"yield_time_ms": 240000}`) returned a single `Script completed\nWall time 41.1 seconds` with `END t=41114`.
  - Source: `resolve_yield_timeout` (`code-mode-runtime/src/service.rs:257-270`) adds 1 s of grace for yields of 10 s or more. It clamps only by `cell_execution_limits.max_yield_time_ms`, which core never sets. [verified-experiment + verified-source]
  - The v3 multi-cell flow also matched the report: a 1000 ms yield returned `Script running with cell ID 1 ... A-start`, and `wait {"cell_id":"1","yield_time_ms":15000}` returned completed `A-end`. Cell ids are sequential numeric strings. [verified-experiment]

### 2.10 Output streaming

- Cell output reaches the model, not the user, through these channels:
  - `text()`/`image()` accumulate output.
  - `yield_control()` flushes early while the cell keeps running.
  - `notify()` injects an extra `custom_tool_call_output` immediately (seen in exp07).
  - `max_output_tokens` and `wait.max_tokens` bound the result.
  - All of these are [verified-experiment] except `yield_control`, which is [verified-source / description].
- Live progress for a human is only visible through nested-tool items in `--json` (`command_execution`, `collab_tool_call`, ...) and through child threads. A codex-ultra progress UI would have to rely on those or on files written by `exec_command`. [inferred]

### 2.11 `code_mode_host` vs `code_mode`, and custom hosts

- **The two flags are separate concerns:**
  - `code_mode` decides *whether the model gets `exec`/`wait`*.
  - `code_mode_host` decides *whether core may spawn the out-of-process host*. It is Stable and on, and is effectively required: without it, code mode either falls back or fails closed. There is no longer an in-process V8 path in core for these features. [verified-experiment, nohost row]
- **Custom or external host:**
  - Only by file placement: a binary named `codex-code-mode-host` beside the running `codex` (or in `codex-resources/`).
  - Verified with `altbin2/`: a copy of `codex` next to a shell proxy that logs argv and then `exec`s the real host. The proxy was invoked with no args (stdio protocol, exp09) and with `--listen grpc+stdio://` under `code_mode_host_grpc` (exp21). Everything worked through the proxy. [verified-experiment]
  - The host CLI also accepts `--listen grpc://IP:PORT` (`code-mode-host/src/main.rs`), but core never connects to an external address (`thread_manager.rs:796-820`). [verified-source]
- **Implications:**
  - A codex-ultra host could wrap the real host, for example to inject a prelude. But it would have to speak the protocol and live next to a *copied* codex binary, which is fragile across upgrades.
  - Using the stock host and putting the runtime in the JS cell is far simpler. [inferred]
- **Packaging:** `scripts/codex_package/README.md:22,56,68` says the host is packaged beside the entrypoint (`--code-mode-host-bin`). There are no user docs for code mode in `docs/`. [verified-source]

### 2.12 js_repl and v8-poc

- `js_repl` and `js_repl_tools_only` are `Stage::Removed` (`features/src/lib.rs:1234,1342`). Legacy config keys are silently skipped (733-738). Code mode is the replacement. [verified-source]
- `v8-poc/src/lib.rs` says "Bazel-wired proof-of-concept crate reserved for future V8 experiments." It exposes only `bazel_target()`, `embedded_v8_version()` and `linked_v8_has_sandbox()`, and is not used at runtime. [verified-source]

### 2.13 Prototype Claude-style workflow runtime (exp18)

Files:
- `/tmp/cxu-scratch-codemode/ws/.cxu/runtime.js`: `agent(prompt, {label, schema})` over `spawn_agent` + `list_agents` polling, a semaphore with `__MAX = 3`, `parallel(thunks)` (failures become `null` and are logged), `pipeline(items, ...stages)` (each item flows independently, a failure gives `null`), `log()`. Schema handling appends a "Reply with ONLY a JSON object matching this JSON Schema" instruction, then runs `JSON.parse` and checks the `required` keys.
- `/tmp/cxu-scratch-codemode/ws/.cxu/workflow.js`: the workflow itself.

Bootstrap, which the model passed verbatim as the `exec` input (`js18.js`). `exec` has no file system, so it reads files through `exec_command`:
```js
// @exec: {"yield_time_ms": 300000}
const r = await tools.exec_command({cmd: 'cat .cxu/runtime.js .cxu/workflow.js', max_output_tokens: 20000});
const AsyncFunction = (async () => {}).constructor;
await new AsyncFunction(r.output)();
```
Workflow: 4 words → stage 1 `agent(..., {schema:{required:['word','color']}})` → stage 2 `agent(uppercase)`, plus `parallel([agent P1, () => Promise.reject(new Error('deliberate'))])`. Output (one `exec` call; run from 12:35:29 to 12:35:55):
```
{"res":[{"word":"ocean","color":"blue","upper":"BLUE"},{"word":"forest","color":"green","upper":"GREEN"},
 {"word":"sun","color":"yellow","upper":"YELLOW"},{"word":"night","color":"black","upper":"BLACK"}],
 "both":["P1",null],"elapsed_ms":15652,
 "log":["color_1 done 3162ms",...,"parallel[1] failed: Error: deliberate","p_9 done 3105ms"]}
```
- Parent `turn.completed` usage: input 23 612, output 264, reasoning 0. The orchestration logic cost the parent model almost nothing *at this scale*. [verified-experiment]
  - **Qualification (verification pass):** each child's final answer is auto-injected into the parent's next request as an `agent_message` FINAL_ANSWER item (§2.8). With 9 one-word answers this is negligible. With many children returning long answers, parent input tokens grow with the sum of all child outputs, plus the cell's own `text()` output. "Parent stays idle" holds for output and reasoning tokens, not for context. [verified-experiment v2-spawn, v7-followup; cost at scale is inferred]

---

## 3. Claim tags

| # | claim | tag | evidence |
|---|---|---|---|
| 1 | `exec` is a freeform JS tool run in a V8 isolate in `codex-code-mode-host` | verified-experiment | exp05 trace; proxy host log |
| 2 | One host process per codex process serves parent and child threads | verified-experiment | exp09 + host-proxy.log (single spawn) |
| 3 | `code_mode`/`code_mode_only` UnderDevelopment, off by default; `code_mode_host`/`code_mode_interrupt` Stable, on | verified-source | features/src/lib.rs:1264-1336 |
| 4 | Feature route shows the "does not advertise Code Mode support" warning | verified-experiment | exp02-19 stream (28 occurrences) |
| 5 | Catalog `tool_mode:"code_mode"` enables exec with no flag and no warning; exec description overridable with `{{ default_exec_yield_time_ms }}` | verified-experiment | exp20 |
| 6 | Missing host: `code_mode` falls back, `code_mode_only`/`disable_in_process_fallback` fail closed | verified-experiment | alt_cm, alt_cm_failclosed, alt_cmo |
| 7 | `disable_in_process_fallback` only read in table form | verified-source + verified-experiment | config/mod.rs:2838-2870; nohost_failclosed |
| 8 | Host located only by file path; no config/env override | verified-source + verified-experiment | install-context lib.rs:175-205; altbin/altbin2 |
| 9 | gRPC host mode works; launched as `--listen grpc+stdio://` | verified-experiment | exp21 |
| 10 | Shell, apply_patch, MCP, goal, view_image, collab tools callable from code | verified-experiment | exp07, exp08, exp10 |
| 11 | Collab tools hidden from code unless `multi_agent_v2.non_code_mode_only=false` | verified-experiment | exp_cmo_default vs exp08 |
| 12 | `Promise.all` over `spawn_agent` works; children run concurrently | verified-experiment | exp06 + trace06 |
| 13 | Default fan-out is 3 children; overflow rejects catchably; configurable | verified-experiment | exp14, exp15 |
| 14 | Completed agents get evicted from `list_agents` once new ones spawn (residency LRU unload under slot pressure, state preserved) | verified-experiment + verified-source | exp14 final LIST; residency.rs:187-329, control.rs:427 |
| 15 | Children also get code mode and can spawn | verified-experiment | exp09 + child request payload |
| 16 | Nested calls obey sandbox, approvals and Pre/PostToolUse hooks; no hook for `exec` itself | verified-experiment | exp07, exp13 |
| 17 | Nested shell calls parallel; MCP parallel only if server/tool declares it | verified-experiment | exp12, exp10, exp11 |
| 18 | Default yield 30 s, overridable by pragma; no upper clamp (150 s cell OK) | verified-experiment | exp07, exp16 |
| 19 | Unawaited promises discarded at cell end; `exit()` ends cell | verified-experiment | exp07 cell 3 |
| 20 | Busy loops terminable with `wait terminate:true` | verified-experiment | exp07 cell 4 |
| 21 | No import/Node/console/structuredClone/TextEncoder/URL; eval/Function/Math.random/Date available | verified-experiment | exp07 cell 2, exp17 |
| 22 | No *explicit* V8 heap cap; default V8 limit applies and exhaustion crashes the shared host (SIGTRAP), which respawns on the next `exec` | verified-experiment (corrected) | runtime/mod.rs:191; service.rs:67; v8-oom |
| 23 | `store/load` persist across cells of a thread; commit only on completion; dropped on terminate; not shared with children | verified-experiment | exp07; v3; v9-store; session_runtime/mod.rs:163-305 |
| 24 | Cells die with the codex process | verified-experiment | exp19 |
| 25 | Turn interrupt terminates active cells | verified-source | tasks/mod.rs:976-1001 |
| 26 | Nested calls from cells that outlive a turn stall until the next sampling step | inferred | per-step worker (mod.rs:225), comment at mod.rs:360 |
| 27 | Spawn calls are serialized by an exclusive tool lock; any exclusive call (incl. `wait_agent`, `apply_patch`) blocks all other nested calls of the step | verified-experiment + verified-source | v6-locks; parallel.rs:286-296; tool_executor.rs:122 |
| 28 | `js_repl` removed; `v8-poc` placeholder | verified-source | features lib.rs:1234,1342,500; v8-poc/src/lib.rs |
| 29 | A Claude-style agent/parallel/pipeline/schema runtime runs in one cell | verified-experiment | exp18 |
| 30 | Undocumented `as_settled`/`stream_settled` globals exist in every cell | verified-experiment + verified-source | v1-cm, v2-spawn; runtime/settled.js |
| 31 | Child FINAL_ANSWERs are auto-injected into the parent's context | verified-experiment | v2-spawn payload 64.json; v7-followup |
| 32 | Stock root prompt forbids collab calls from `exec`; overridable via `root_agent_usage_hint_text` / `multi_agent_mode_hint_text` | verified-experiment | v2-spawn, v7-followup |
| 33 | Multi-agent v2 comes from catalog `multi_agent_version`, not the `multi_agent_v2` flag (Stable, off) | verified-experiment + verified-source | `codex features list`; catalog_orig.json; config/mod.rs:1707-1714 |
| 34 | `followup_task` re-runs a completed (still-resident) child | verified-experiment | v7-followup |
| 35 | PreToolUse deny on a nested call rejects the JS promise | verified-experiment | v4-hooks |

---

## 4. Implications for codex-ultra

1. **The orchestrator can be plain JS inside one `exec` cell.**
   - Ship `runtime.js` (agent/parallel/pipeline/phase/log/budget) and have the model emit a fixed 3-line bootstrap that `cat`s the runtime plus the workflow file via `exec_command` and evaluates them with `AsyncFunction`.
   - The parent model then stays idle. exp18's parent turn used 264 output tokens for 9 agents. However, every child's final answer is still injected into the parent's context as a FINAL_ANSWER `agent_message` (§2.8). Tell children to keep final answers short, or to write bulky results to files, so parent input stays small.
2. **Enable through a model catalog file, not feature flags.**
   - Generate `catalog.json` from `codex debug models`, set `tool_mode:"code_mode"`, and override `model_messages.tools.code_mode.exec.description` with codex-ultra instructions (for example "to run a workflow, call exec with exactly: ...").
   - Pass it with `-c model_catalog_json=...` (a per-invocation `-c` or a profile), so the user config stays untouched.
   - This removes the per-turn warning and frames the tool. It is still an under-development path, so pin and re-test it per codex version.
3. **Always pass `-c features.multi_agent_v2.non_code_mode_only=false`**, otherwise `agent()` cannot reach `spawn_agent`. Set `features.multi_agent_v2.max_concurrent_threads_per_session` to the desired fan-out plus 1 (default 4 means 3 children). Also keep a JS-side semaphore, and treat `agent thread limit reached` as retryable.
   - **Also override the stock prompt text**, which tells the model that collab tools "cannot be called from inside `functions.exec`" and not to spawn sub-agents unless asked. Use `-c features.multi_agent_v2.root_agent_usage_hint_text=...` and `-c features.multi_agent_v2.multi_agent_mode_hint_text=...` (verified, §2.8).
   - Multi-agent v2 itself depends on the catalog entry's `multi_agent_version: "v2"`. `gpt-5.6-luna` is `v1`, which has different tools. To force v2 there, either edit the catalog entry or enable the feature (`features.multi_agent_v2.enabled=true`): an enabled flag overrides the model's value (`config/mod.rs:1687-1695`, 1707-1714) [verified-source; not run].
   - **Never call `wait_agent` from inside the cell.** It takes the exclusive tool lock and stalls every other nested call for its whole timeout (§2.7). Poll `list_agents`, which takes the read lock. Keep long-running `exec_command` calls out of the spawn path for the same reason.
4. **Read child results promptly, keyed by canonical task name.**
   - `wait_agent` returns no content.
   - Completed agents are unloaded (LRU) once new spawns need slots, and then vanish from `list_agents`.
   - The runtime should cache each `completed` value the first time it sees it, using unique task names (label plus sequence).
5. **Enforce schemas in the runtime.** There is no StructuredOutput tool for children. Use prompt-embedded JSON Schema, `JSON.parse`, and validation. On failure, retry with `followup_task` (verified on a completed, still-resident child; untested once the child has been unloaded) or a fresh `spawn_agent`, up to N times (Claude uses 5).
   - The undocumented `as_settled()` global is a convenient `Promise.allSettled` that yields in settlement order (§2.4).
   - Do not depend on it, since it is not part of the documented surface.
6. **Determinism and resume are codex-ultra's job.**
   - `Date.now`/`Math.random` are live, `store()` is memory-only and commits only on cell completion, and cells die with the process.
   - For Claude-style resume, journal each agent call (prompt-hash → result) to a file via `exec_command`/`apply_patch` and replay on restart.
7. **Set `// @exec: {"yield_time_ms": <large>}`** in the bootstrap so the whole workflow finishes in one cell, avoiding `wait` round-trips and cross-turn stalls. If the workflow outlives the yield, the model must call `wait {cell_id}` in a loop.
8. **Progress and observability:** the `exec` cell has no `--json` item. Use nested `command_execution`/`collab_tool_call` items, child threads, or have the runtime write a progress file. Hooks see nested calls but not the cell.
9. **Security and approval behaviour is inherited.** Nested shell and patch calls go through the sandbox, the guardian or approvals, and hooks. The user's agentmemory hooks will fire for every nested tool call. Children inherit tools and code mode, so recursive fan-out needs limits.
10. **Don't build a custom host.** Discovery is by file placement next to a copied binary; the stock host plus a JS prelude is enough.
11. **Guard memory in the runtime.**
    - One host process serves every thread, and V8 heap exhaustion kills it with SIGTRAP (§2.5). One runaway cell, parent or child, drops all in-flight cells and all `store()` data.
    - Keep large child outputs out of JS memory (files plus paths). Journal to disk so a host crash is recoverable.

---

## 5. Open questions

- ~~Is `followup_task` on a completed (idle) child reliable for schema-repair retries?~~ **Answered (verification pass):** yes, for a still-resident child (v7-followup). Still open: does `followup_task` reload an *unloaded* child?
- ~~When exactly are completed agents evicted from `list_agents`?~~ **Answered (verification pass):** only under slot pressure. A new spawn triggers an LRU unload of an idle child (`residency.rs:187-329`). Answered at the [verified-source] level, consistent with exp14.
- Does `--json` or app-server expose any event for the `exec` cell itself (start/end/output) that a UI could subscribe to? None was seen in `codex exec --json`.
- Live TUI behaviour of `code_mode_interrupt` (Esc mid-cell) was not exercised; it is only source-verified.
- ~~Is `store()` truly isolated per thread?~~ **Answered (verification pass):** yes. v9-store shows the parent's committed key is `undefined` in the child's own `exec`.
- How stable are `tool_mode` and `model_messages.tools.code_mode` in the catalog schema across Codex releases, given that code mode is UnderDevelopment?
- Child token usage and cost: the parent's `turn.completed` usage does not include children. How do you get aggregate usage for a codex-ultra `budget` API?
- Do Bedrock or OpenAI catalog models that natively advertise `tool_mode` behave differently? For example, is `code_mode_only` the intended default for advertised models?

---

## 6. Feasibility verdict

**Yes.** Codex code mode can host a Claude-style workflow runtime today.
- **Working as-is:** `agent()`, `parallel`, `pipeline` and schema-checked results all ran in a single `exec` cell (exp18). Real concurrency came from `Promise.all` over `collaboration__spawn_agent` (exp06/exp15), and failures were isolated to `null`.
- **Required settings:** `code_mode` (via catalog `tool_mode` or the feature), `features.multi_agent_v2.non_code_mode_only=false`, and a raised `max_concurrent_threads_per_session` for fan-out above 3. You should also override `root_agent_usage_hint_text` and `multi_agent_mode_hint_text`, because the stock text tells the model that exactly this usage is impossible or forbidden.
- **Caveats found by the verification pass:**
  - Exclusive-lock serialization: never `wait_agent` from a cell.
  - Child FINAL_ANSWERs accumulate in the parent's context.
  - Heap exhaustion in any cell crashes the single shared host.
  - Spawn and poll calls are invisible in `codex exec --json`.
- **What it lacks compared to Claude's runtime**, all of which codex-ultra must implement in JS or files:
  - native structured output (it is JSON.parse plus retries)
  - determinism guards
  - durable resume (in-memory store, cells die with the process)
  - a first-class progress channel
  - stability guarantees (the core flags are UnderDevelopment)

---

## Verification (adversarial pass)

**Method.** The pass re-ran experiments independently in `/tmp/cxu-scratch-cmverify/` with its own scratch homes:
- `codexhome/` is a copy of `~/.codex/config.toml` with all `[mcp_servers.*]` and `[hooks.*]` tables stripped and no `hooks.json`.
- `codexhome_hooks/` is the same plus my own `hooks.json`, which runs `scripts/hook.py`.
- Driver: `scripts/run.sh NAME JSFILE [args]`, which wraps
  `CODEX_HOME=... CODEX_ROLLOUT_TRACE_ROOT=$B/trace-NAME timeout 300 codex exec --skip-git-repo-check -s read-only --json -c suppress_unstable_features_warning=true [args] "<verbatim-exec prompt + JS>"`.
- Multi-step prompts are `scripts/p3.txt`, `p8.txt` and `p9.txt`. `scripts/batch.sh` holds v9-v11.
- Tool I/O was read from the rollout-trace request payloads (`scripts/trace_io.py`).
- Versions: codex-cli 0.167.1, `global.openai.gpt-6.1-sol` on Bedrock. Source tag rust-v0.167.1 (read-only).

| # | claim (report location) | result | evidence |
|---|---|---|---|
| 1 | Flag stages and defaults (§1, §2.2) | **confirmed**, extended | `CODEX_HOME=.../codexhome codex features list`: `code_mode under development false`, `code_mode_host stable true`, `code_mode_host_grpc under development false`, `code_mode_interrupt stable true`, `code_mode_only under development false`, `code_mode_tool_search under development false`, `js_repl removed`, `js_repl_tools_only removed`, `multi_agent stable true`, **`multi_agent_v2 stable false`** |
| 2 | `exec` is a freeform tool and `wait` a function tool; wait schema (§2.1, §2.4) | **confirmed** | v5-catalog request tools: `exec` `type: custom`, `wait` `type: function`. `execute_spec.rs` grammar `PRAGMA_LINE: /[ \t]*\/\/ @exec:[^\r\n]*/`. `wait_spec.rs`: `cell_id` required, `yield_time_ms`, `max_tokens`, `terminate`, `additionalProperties: false`, "Defaults to 10000 ms" / "10000 tokens" |
| 3 | Feature-route warning text (§2.3) | **confirmed** verbatim | v1-cm/v4/v10 stream item `{"type":"error","message":"Code Mode is enabled in configuration, but model \`global.openai.gpt-6.1-sol\` does not advertise Code Mode support. ..."}`. Every catalog entry has `tool_mode: null` (`catalog_orig.json`) |
| 4 | Catalog route: no warning, custom exec description with `{{ }}` substitution, guidance appended (§2.3) | **confirmed** | v5-catalog (`-c model_catalog_json="/tmp/cxu-scratch-cmverify/catalog_cm.json"`, no flag): 0 "code mode" lines in stderr and no warning item. The exec description became `VERIFY-CUSTOM-EXEC. Run JS. yield default 30000 ms. Unknown {{ foo_bar }} stays.` plus the deferred-tools guidance, so unknown placeholders stay literal |
| 5 | `--disable code_mode_host` falls back to direct tools (§2.3) | **confirmed** | v10-nohost: item `Code Mode is unavailable because code-mode host is disabled. Falling back to direct tools; ...`. The request tools have no `exec`/`wait` (`exec_command, write_stdin, ..., apply_patch, ...`) |
| 6 | `code_mode_only` model-visible tools (§2.4) | **corrected** | v10-cmo, no collab override: `exec(custom), wait, request_user_input, request_user_input_async, clock(namespace), collaboration(namespace)`. The direct `collaboration` namespace was omitted from the report. The exec description length is config-dependent (14 027 chars here vs 19 783 in exp08) |
| 7 | Collab tools hidden from code by default and exposed by `non_code_mode_only=false` (§2.4) | **confirmed** | v1-cm `ALL_TOOLS=["apply_patch","clock__curr_time","create_goal","exec_command","get_goal","update_goal","view_image","write_stdin"]`. v2-spawn adds `collaboration__{followup_task,interrupt_agent,list_agents,send_message,spawn_agent,wait_agent}` |
| 8 | MCP resource tools are in `ALL_TOOLS` (§1, §2.4) | **corrected** | Absent in v1-cm and v2-spawn (no MCP servers). `spec_plan.rs:1278-1280` adds them only if `mcp.has_servers()` or `CodeModeOnly` |
| 9 | Parallel spawns; default limit 3 children; catchable overflow (§1, §2.8) | **confirmed** | v2-spawn `SPAWNS=[{"i":0,"s":"fulfilled","v":{"task_name":"/root/q1"},"t":37},...q2 t=60, q3 t=90,{"i":3,"s":"rejected","v":"collab spawn failed: agent thread limit reached","t":94}]`, then `LIST={... q1..q3 completed} t=9197` |
| 10 | "Spawn is exclusive-lock" [inferred] (§2.7, row 27) | **confirmed and upgraded**; major omission added | v6-locks: `A: patch latency while 6s shell in flight = 5590ms; total=6092ms` and `B: wait_agent={"message":"Wait timed out.","timed_out":true} exec_command latency during wait_agent=9769ms list_agents latency=9616ms total=10070ms`. Source: `tools/src/tool_executor.rs:122` default `false`; `parallel.rs:286-296` |
| 11 | Children get code mode and collab tools (§2.8) | **confirmed** | v2-spawn child request payloads `21/32/33.json`: `exec, wait, exec_command, write_stdin, request_user_input, clock, apply_patch, view_image, collaboration, get_goal, create_goal, update_goal`. In v9/v12 the child really called `exec` (trace `custom_tool_call` `text('child-load=' + ...)`) |
| 12 | One host process serves parent and children (§1, §2.1) | **confirmed** | v12-onehost: RSS watcher (`scripts/watch.sh`, scratch-CODEX_HOME hosts only) saw a single pid (`46 pid=190121`) for the whole run while both `/root` and `/root/s1` executed cells. Source: `code-mode/src/remote_session.rs` "one lazily spawned process host" |
| 13 | Nested calls fire Pre/PostToolUse; no hook for `exec` (§2.6) | **confirmed**, extended | v4-hooks (`CODEX_HOME_OVERRIDE=codexhome_hooks SANDBOX="-s workspace-write" scripts/run.sh v4-hooks scripts/v4.js --enable code_mode --dangerously-bypass-hook-trust`): Pre/Post `Bash` and `apply_patch`, `tool_use_id` `exec-<uuid>`, no `exec`/`wait` events. **New:** a deny produced `B-REJECT=Command blocked by PreToolUse hook: cxu-test hook denied BLOCKME. Command: echo BLOCKME` |
| 14 | 3x `sleep 3` shell in parallel ≈ 3.1 s (§2.7) | **confirmed** | v9-store cell 1: `SHELL3 elapsed=3068 ["d1\n","d2\n","d3\n"]` |
| 15 | Yield/wait/terminate, store commit-on-completion, drop-on-terminate (§2.5) | **confirmed** | v3 (`p3.txt`): `Script running with cell ID 1 ... A-start`; concurrent `B load k1=undefined`; `wait {"cell_id":"1","yield_time_ms":15000}` gave `A-end`; `C load k1="v1"`; `wait {"cell_id":"4","terminate":true}` gave `Script terminated\nWall time 0.0 seconds`; `E load k2=undefined k1="v1"` |
| 16 | No upper clamp on `yield_time_ms` (§2.5) | **confirmed** (41 s, not 150 s) | v7-followup: one `exec` returned `Script completed\nWall time 41.1 seconds ... END t=41114`. `service.rs:257-270` clamps only by `max_yield_time_ms`, which core never sets |
| 17 | JS environment (§1, §2.5) | **confirmed** | v1-cm: `now=number rnd=number console=undefined sc=undefined te=undefined url=undefined fetch=undefined process=undefined require=undefined Deno=undefined` |
| 18 | "No V8 heap limit is configured" (§1, §2.5, row 22) | **corrected** (misleading) | v8-oom (`p8.txt`, watchdog `scripts/watch.sh`): host RSS rose to `rss_kb=1460180`, then `exec` returned `code-mode host exited with status signal: 5 (SIGTRAP) (core dumped)`. Call 2 on a new host pid returned `alive-after: object`. A default V8 limit applies, and hitting it kills the shared host |
| 19 | `store()` isolated per thread (open question) | **confirmed** (question settled) | v9-store: `parent-load="from-parent"` vs the child's own exec output `child-load=undefined` |
| 20 | SIGINT kills cell and host; no late side effect (§2.9) | **confirmed** | v11-sigint (`scripts/batch.sh`): `early seen 13:23:49`, `hosts before: 185913`, `SIGINT 13:23:52.04`, `codex exit=1 13:23:52.07`, `hosts after:` (empty), `late exists after 35s: n` |
| 21 | `followup_task` on a completed child "untested" (§2.8, §4.5, §5) | **verified** (was untested) | v7-followup: `P1={"agent_name":"/root/f1","agent_status":{"completed":"first-f1"}} t=3060`, `FOLLOWUP=""`, `P2=...{"completed":"second-f1"} t=6112` |
| 22 | Completed agents "evicted" from `list_agents` (§2.8, row 14) | **confirmed at source level** (mechanism added) | `agent/control/residency.rs:1,187-329` LRU unload of idle children under slot pressure; `agent/control.rs:427` skips unloaded threads. Not re-run live |
| 23 | `--json`: no item for `exec`; `collab_tool_call` for `wait_agent` (§2.6) | **confirmed**, extended | Item-type counts: v2-spawn/v7 have only `agent_message` + `error` (no spawn/list/followup items). v6 has `collab_tool_call tool:"wait"`. v4 has one `command_execution` for two nested shell calls (the denied one emits nothing) |
| 24 | "Orchestration cost the parent almost nothing" / "parent stays idle" (§2.13, §4.1) | **corrected** (overclaim at scale) | v2-spawn parent request `payloads/64.json` holds one `agent_message` per child: `"Message Type: FINAL_ANSWER\nTask name: /root\nSender: /root/q3\nPayload:\npong-q3"`. v7 shows two (`first-f1`, `second-f1`). Template: `context/inter_agent_completion_message.rs:44` |
| 25 | (omission) The stock prompt says collab tools are absent from `exec` and discourages spawning | **added** | v2-spawn root developer message: "Note that collaboration tools cannot be called from inside `functions.exec` ..." and "`<multi_agent_mode>Any earlier instruction enabling proactive multi-agent delegation no longer applies. Do not spawn sub-agents unless ...`". In v7, `-c 'features.multi_agent_v2.root_agent_usage_hint_text="ROOTHINT-OVERRIDE ..."' -c 'features.multi_agent_v2.multi_agent_mode_hint_text="MODEHINT-OVERRIDE"'` replaced both, with 0 occurrences of the stock sentences |
| 26 | (omission) `as_settled`/`stream_settled` globals | **added** | v1-cm `GLOBALS=[..., "exit","as_settled","stream_settled"]`; used live in v2-spawn; `code-mode-runtime/src/runtime/settled.js` |
| 27 | (omission) Multi-agent v2 comes from the catalog, not the flag | **added** | `catalog_orig.json`: `multi_agent_version` is `v2` for all gpt-6*, gpt-5.6-sol and gpt-5.6-terra entries, `v1` for gpt-5.6-luna; the flag is `stable false`; `config/mod.rs:1687-1714` |
| 28 | MCP parallel iff server opt-in or `readOnlyHint` (§1, §2.7) | **confirmed at source level only** | `handlers/mcp.rs:172-185` and its two unit tests. Not re-run live (no MCP server in the scratch home). exp11 changed three variables at once, so the experiment does not isolate either condition |
| 29 | Host found only by file placement, no env override (§2.3, §2.11) | **confirmed at source level** | `install-context/src/lib.rs:174-205` (bundled resource, then bin_dir/release_dir/current_exe dir; only `CODEX_MANAGED_BY_*` env vars, which affect install method). The original `altbin` artefacts exist (`/tmp/cxu-scratch-codemode/host-proxy.log`: `argv: .../altbin2/codex-code-mode-host` and `... --listen grpc+stdio://`). Not re-run |
| 30 | Turn interrupt terminates active cells (`code_mode_interrupt`) (§2.9) | **unverifiable here** | Headless `codex exec` has no turn-interrupt path besides killing the process. Source only (`tasks/mod.rs:976-1001`) |

**Net assessment.** The core mechanics are accurate: tools, grammar, flags, the catalog route, fallback, sandbox/approval/hook parity, yield/wait/terminate, store semantics, the fan-out limit, process death on SIGINT, and the end-to-end feasibility verdict. The pass made two factual corrections:
- the `code_mode_only` tool list (missing the direct `collaboration` namespace)
- MCP resource tools listed as always present

It made one misleading claim precise: no explicit heap cap, but the default limit applies, and exhausting it crashes the shared host.

It downgraded one overclaim: the "parent costs almost nothing", because child FINAL_ANSWERs accumulate in parent context.

The report's biggest weakness was omissions that matter directly for a workflow runtime:
- `wait_agent` and other exclusive tools stall every nested call in the step
- the stock prompt text tells the model that the very usage is impossible or forbidden (fixable with two `-c` overrides)
- multi-agent v2 is catalog-driven
- the undocumented `as_settled` helper
- spawn and poll calls are invisible in `--json`
