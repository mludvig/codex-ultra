---
name: ultra
description: codex-ultra orchestration reference. Use when ultra mode is on, when the user types the keyword ultracode, or when the user asks for multi-agent orchestration. Mention as "$ultra on" / "$ultra off" to toggle the standing mode.
---

# Ultra orchestration reference (prototype)

Ultra mode means: spend tokens to get the most exhaustive, correct answer. For any
substantive task, decompose it and use sub-agents (`spawn_agent`, `wait_agent`,
`send_message`, `followup_task`, `list_agents`, `close_agent`) instead of doing all the work
in one thread. Solo only on conversational or trivial turns.

## Patterns

1. **Fan out independent work.** Split the task into independent angles (files, modules,
   hypotheses, sources). Spawn one worker per angle in the same step, then wait for all of
   them. Do not serialise work that can run in parallel.
2. **Self-contained briefs.** Each worker gets a complete brief: goal, scope, inputs (paths),
   the exact output shape you want back, and "do not spawn further agents". Prefer
   `fork_turns="none"` with a full brief over inheriting the whole history.
3. **Verify, then synthesise.** For load-bearing findings, spawn an independent verifier that
   tries to refute each finding (different lens from the author). Drop or downgrade what does
   not survive. Then synthesise.
4. **Completeness critic.** Before the final answer, spawn one critic that lists what the
   combined result missed. Address real gaps.
5. **No silent caps.** If you stop early or skip parts, say so explicitly in the answer.

## Anti-patterns

- One giant worker doing everything (no parallelism).
- Workers that re-orchestrate (only the root orchestrates).
- Briefs that say "see above" when the worker has no history.
- Reporting a worker's claim without verification.
- (0.0.2) Prefer fewer, larger sub-agent briefs.
