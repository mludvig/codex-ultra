# Research (rounds 1–2 — 2026-11-13)

Seven researchers plus seven adversarial verifiers plus one completeness critic.
Load-bearing claims were confirmed by live experiment where feasible (Codex
0.167.1 on Bedrock `gpt-6.1-sol`; Claude Code 2.1.323 via `claude-aws`).
Every claim is tagged `[verified-experiment]`, `[verified-source]` or
`[inferred]`. Each report ends with a "Verification (adversarial pass)" section.

| # | Report | Topic |
|---|---|---|
| 01 | [claude-workflow-runtime](01-claude-workflow-runtime.md) | CC Workflow tool internals: vm sandbox, agent()/StructuredOutput, cache keys, journal/resume, limits |
| 02 | [claude-ultracode-mode](02-claude-ultracode-mode.md) | How ultracode turns on, the reminders and auto-loaded skill it injects, the keyword trigger, the effect on behaviour |
| 03 | [codex-multi-agent](03-codex-multi-agent.md) | Codex V1/V2 sub-agent tools, roles, limits, message board, SubagentStop gating |
| 04 | [codex-extension-points](04-codex-extension-points.md) | Hooks (Stop block loop), goals, skills, plugins, collaboration modes, prompt layers, profiles |
| 05 | [codex-programmatic-control](05-codex-programmatic-control.md) | exec --json/--output-schema, SDKs, app-server, injecting into a live TUI (`codex queue`, socket) |
| 06 | [codex-code-mode](06-codex-code-mode.md) | Code mode (V8 `exec` cells calling tools): can host a CC-style runtime natively |
| 07 | [prior-art](07-prior-art.md) | Existing projects (ultracodex, plugin-ultracode, oh-my-codex, …), official guidance, pitfalls |
| 08 | [gaps-and-contradictions](08-gaps-and-contradictions.md) | Critic: resolved contradictions, new experiments, open load-bearing gaps G1–G10 |

Round 2 (gap closing: five researchers, five adversarial verifiers and one
completeness critic; Codex 0.167.1, 0.167.2 and spot checks on 0.168.0):

| # | Report | Topic |
|---|---|---|
| 09 | [tui-code-mode](09-tui-code-mode.md) | G1 code mode in the TUI and app-server, G9 recursion levers, concurrency 8/12/16, G10 approvals |
| 10 | [code-mode-runtime-prototype](10-code-mode-runtime-prototype.md) | CC-compatible runtime in a code-mode cell: G2 bootstrap/compliance, G3 repair, G5 context growth |
| 11 | [mcp-hosted-runtime-and-notifications](11-mcp-hosted-runtime-and-notifications.md) | G4 long and async MCP workflows, completion notification paths, worker transports, G6 daemon parity |
| 12 | [standing-mode-and-trust](12-standing-mode-and-trust.md) | G7 hook trust without bypass, plugin packaging, toggle UX, on/off behaviour measurement |
| 13 | [prior-art-engines-deep-read](13-prior-art-engines-deep-read.md) | Five engines read and tested; reuse verdicts; Linux nested-sandbox failure |
| 14 | [round2-critique](14-round2-critique.md) | Critic: yield fixed by config, steering a blocked cell, hook channel does not leak, remaining gaps |
| 15 | [durability-and-0168](15-durability-and-0168.md) | Design round: daemon drain/SIGKILL, adopt-on-re-entry (0 duplicates), 0.168.0 re-checks |
| 16 | [hook-channel-mode-behaviour](16-hook-channel-mode-behaviour.md) | Design round: compaction re-injection, steer re-block, over-trigger 39% to 3% with mode text v2 |

Implementation round (2026-11-14; Codex 0.167.1, 0.167.2 and 0.168.0):

| # | Report | Topic |
|---|---|---|
| 17 | [m0-surface-check](17-m0-surface-check.md) | M0: 19-check contract probe on a mock model (all pass n=5), scratch harness, app-server driver; provider-catalog finding |
| 18 | [m1-runtime-core](18-m1-runtime-core.md) | M1: `cxu.js` core, 29 unit tests, live Esc/SIGTERM adoption 9/9 with 0 duplicates; forced `rm` escalates for approval; SIGPIPE ignored; auth strings |
| 19 | [m2-plugin](19-m2-plugin.md) | M2: plugin hooks, `cxu_admin` installer, 24 live checks on a mock model (all pass, three binaries); Stop reason arrives XML-escaped; PreToolUse deny rejects the cell promise; PostToolUse poll cost |
| 20 | [m2-real-model](20-m2-real-model.md) | M2 real-model checks with the shipped FULL: over-trigger 0/84 borderline and 50/50 substantive; steer 5/5; FULL re-injected after 16/16 compactions; the approval reviewer looks like a root in traces |
| 21 | [toggles-reach-the-model](21-toggles-reach-the-model.md) | ADR 0021: toggles pass through with their banner; real model relays it 12/12 in one sentence with no tool call; mock 48/48 on 0.168.0 and 0.169.0; sandbox alias needed on PATH for `/tmp` homes |
| 22 | [workers-do-the-step](22-workers-do-the-step.md) | ADR 0022: under the user's AGENTS.md, implement agents refused when the root pasted the user's request (quoted consent) or the frame named plan rules; with root-written implement prompts and a `BLOCKED:` marker, sub-agents built the feature in 5/5 real-model sessions (HEAD also 5/5); amending AGENTS.md to exempt sub-agents does not fix a root that pastes the request (2/5) |
| 23 | [read-only-sandbox](23-read-only-sandbox.md) | ADR 0023: an untrusted-by-omission folder runs `:read-only`, so the runtime cannot write state; 6.1 escalated every runtime command (194 reviews, ~40% of tokens), 6.2 stopped. Runs now per project, a write probe fails fast with a trust hint, `ultra on` warns, 7-day pruning; mock 52/52 on 0.170.0 and 0.169.1 |
| 24 | [refine-live](24-refine-live.md) | ADR 0025: `$codex-ultra:refine` live on 0.172.0: the skill stays out of the catalog (with a positive control); a stop, the hook-recorded reply and the resume of the same run work end to end; the model relays the report only when the skill says the final message is the report; when the task says "ask me first", the model asks itself in 3 of 6 turns; a full run is 36-39 agents in 6-8 min |

`experiments/` holds the scripts the agents wrote (hooks, MCP probes, code-mode
runtime prototypes, runners). Bulky traces and scratch homes are not kept; they
lived under `/tmp/cxu-scratch-*`. Report citations to `/tmp/...` artifacts refer to those.

## Headline findings

- **CC "ultracode" is mostly prompting.** It sends a full reminder, auto-loads
  the ~17 KB workflow-authoring skill once, adds a sparse reminder about every
  10 turns, and sends an exit reminder. It also lifts some caps. The system
  prompt and tool description are unchanged (02). The real machinery is the
  Workflow runtime: a frozen vm realm, schema-forced StructuredOutput subagents,
  a hash-chained journal with resume, and background completion notifications (01).
- **Codex has no deterministic orchestration natively.** Native V2 sub-agents
  are model-driven, with no barrier, schema or journal (03). OpenAI maintainers
  point to skills (07).
- **Codex's building blocks are strong:**
  - Stop/SubagentStop hooks can `block` to force continuation, and
    SubagentStop can gate a child until its JSON is valid (03, 04).
  - `--output-schema` gives strict final output (05).
  - Code mode lets model-submitted JS call `spawn_agent`/shell/MCP with `Promise.all`.
    A CC-style runtime ran inside one cell. Spawning from code also avoids the
    cross-model encryption problem (06, 08).
  - An unsandboxed MCP server can launch sandboxed `codex exec` workers (08).
  - External processes can inject turns into a live TUI via `codex queue` or the
    app-server socket (05).
- **Standing-mode levers:**
  - Hooks: SessionStart re-fires after compaction, UserPromptSubmit is root-only,
    SubagentStart reaches children.
  - Built-in `model_reasoning_effort="ultra"` gives proactive-delegation text plus
    xhigh on the wire.
  - developer_instructions and profiles also work, but they leak into children
    and detach the TUI from the daemon (04, 08).

## Round-2 headline findings

- **An in-session code-mode runtime is viable as the default engine** (09, 10, 14).
  - Compliance is high: 60/60 substantive tasks ran a workflow, and so did 30/30
    turns after compaction.
  - Setting `[features.code_mode] default_exec_yield_time_ms` keeps workflow
    cells blocked: 13/13 runs, cells up to 17 minutes.
  - `instant_interrupt` still lets the user steer a blocked cell.
  - Cache keys and resume match CC byte for byte.
  - `[features.code_mode] enabled = true` is picked up per new thread with no
    daemon restart.
- **Code mode's weaknesses:**
  - Esc or a daemon restart kills the cell, but its children keep running.
  - Nested calls stall while the thread is idle.
  - Over-triggering on borderline prompts was about 20% (round 2); report 16
    measured 39% with the v1 mode text and 3% with v2.
  - Steering turns a blocked cell back into polling, which costs 3–5x the root
    tokens.
- **The MCP-hosted async runner is the durable path** (11). Its detached runner
  survives Esc, TUI exit and daemon restarts. A socket `turn/start` with
  `toolOutput` delivers a CC-style completion notification in about 10 ms.
- **Standing mode via a plugin with hooks** (12, 14).
  - Trust hashes computed offline let the hooks run with no dialog. They
    reproduced 13/13 hashes, including the user's real agentmemory rows.
  - Hook context reached 0 of 1,398 child requests, whereas
    `developer_instructions`, AGENTS.md and skills reached every child.
  - With the mode on, structured fan-out (reviewers, verifier, critic) happened
    in 5/5 runs, and in 0/5 with it off.
- **Recursion** (09): a PreToolUse deny keyed on `agent_id`, or subagent
  instructions, gave 0 grandchildren. Catalog lever A only works if every catalog
  entry is nulled.
- **Nested sandboxes on Linux** (13): an engine launched from a Codex shell
  cannot sandbox its workers. Run the engine in-session or MCP-hosted, never as a
  nested shell CLI.
- **Still open** (14 §5):
  - G8, the OpenAI direct provider, cannot be tested here (Bedrock only).
  - Installing into the real home needs user consent.
  - A daemon restart in the middle of a code-mode cell is untested.
  - Nothing yet shows that workflow answers beat solo answers on quality.
