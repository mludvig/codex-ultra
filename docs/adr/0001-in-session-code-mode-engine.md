# 0001. In-session code-mode engine for v1; durable host deferred

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
Codex has no deterministic orchestration. The design panel produced three hosts: A, an in-session code-mode cell; B, a detached MCP-launched runner with private worker threads; C, hooks only, with the model as scheduler. In-session cells block for the whole workflow (13/13, report 14 E-A) and stay steerable (5/5, report 16 E3). Their children are native threads under the user's sandbox, which avoids the Linux nested-sandbox failure (25/25, report 13 V1).

## Decision
v1 runs each workflow inside one blocking code-mode `exec` cell. The cell loads the canonical runtime (ADR 0003) and drives native multi-agent V2 children through `tools.collaboration__*`. B's detached runner is deferred to an opt-in v2 "background" mode. Building it needs two things first: restart survival shown at n≥3, and explicit user consent to socket delivery.

## Consequences
Nothing survives TUI exit or a daemon SIGKILL except what journal re-execution recovers (ADR 0004). There is no CC-style background `<task-notification>`.

Alternatives considered:
- **B now: rejected.** It needs one server per thread, a private worker home, and a delivery matrix untested off Bedrock (G8), at about 2.2k LOC. Judges scored it 6.5, 8 and 4.
- **C as the engine: rejected.** All its evidence is n=1 and exec-only, and fan-out and barriers stay prose. Its hook checks are grafted instead (ADR 0008, ADR 0012).
- **Both hosts at once: rejected** as speculative.
