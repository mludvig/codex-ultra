# 0013. Plan confirmation requires a new user turn

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
Principle 7 requires the user to confirm the plan before implementation. A runtime flag alone is not enough, because the model could re-run with `confirmed: true` in the same turn.

## Decision
Workflows declared `writes: true` stop after the scout, the plan and the plan critique, with status `awaiting_confirmation`. The runtime accepts `confirmed: true` only if the UPS hook has recorded a non-toggle user prompt in this thread after the awaiting result. The confirmed re-run reuses the journaled scout and plan.

## Consequences
Ad-hoc root edits made outside workflows stay ungated. That part of principle 7 is prose-only.

Workflows not declared `writes: true` are not gated either. Nothing stops their children from editing under `workspace-write`. So until M8 ships, principle 7 is prose-only for every workflow.

Alternatives considered:
- **C's implementer lock by spawn denial: rejected.** It needs roles.
- **MCP approval prompts: rejected.** There is no MCP server in v1.
- **Prose only: rejected.** The model could confirm its own plan.
