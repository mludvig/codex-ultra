# Research (round 1 — 2026-11-13)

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
