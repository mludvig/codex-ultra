# 0016. Deny sandbox escalation requests from codex-ultra workers

- Status: **Rejected** by the user, 2026-11-14. Worker escalations use Codex's normal approval flow; the `rm -rf .git` exposure below is an accepted risk. (Earlier revised by the plan critique, `docs/design/plan-critique.md`.)
- Date: 2026-11-13

## Context
Under the user's `approvals_reviewer = "auto_review"`, a read-only worker asked to escalate its writes and auto_review approved them. The approvals included `rm -rf .git` (report 13 V3, 2/2). codex-ultra multiplies the number of workers and tells verifiers to experiment, which raises this exposure.

The first draft used a PreToolUse handler matching `exec_command`. That cannot work:
- Shell calls reach PreToolUse as `tool_name: "Bash"` (`core/src/tools/hook_names.rs:53-56`, [verified-source]).
- The payload is `{command}` only, with no escalation field (`core/src/tools/handlers/unified_exec/exec_command.rs:337-347`, [verified-source]).
- Live on 0.168.0, an `exec_command` matcher fired 0 times while a `Bash` matcher fired 6 times in the same run (plan critique, mock model, n=1).

The approval path runs PermissionRequest hooks first, and a hook deny wins before any reviewer is asked (`core/src/tools/approvals.rs:594-618`, [verified-source]). Exec, network and MCP-tool approvals all go through this path (`approvals.rs:544-557`). The guardian circuit breaker counts only guardian denials (`ext/guardian-reviewer/src/review.rs:224`, [verified-source]).

## Decision
A PermissionRequest handler with **no matcher** denies every approval request from a codex-ultra child, and tells the child to keep its experiments in its scratch dir. Root and non-codex-ultra agents pass untouched.
- A child counts as a codex-ultra child when the payload's `agent_id` has an `agents/<agent_id>` record, written at SubagentStart.
- The payload is `{tool_name: "Bash", tool_input: {command, description}, agent_id, agent_type, ...}`. `description` is the model's justification.
- The output is `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"deny","message":"..."}}}` (`hooks/src/schema.rs:190-227`).

Verified live on 0.168.0 (plan critique, mock model, n=2 runs):
- The child's `require_escalated` call was Rejected with the hook message, and no guardian request reached the model.
- The child turn then continued.
- With the hooks untrusted, the same run sent the escalations to the guardian instead.

## Consequences
- The hook runs only on approval requests, not on every shell command, so its cost is negligible.
- Hook denials do not feed the guardian breaker, so codex-ultra workers no longer trip it through escalations. MCP elicitations use a separate guardian path (`core/src/session/mcp.rs:926`) that this hook does not cover.
- Workers cannot do legitimate out-of-sandbox actions, such as global installs or network access that needs approval. They also cannot get MCP tool calls that need approval.

Alternatives considered:
- **PreToolUse on the shell tool: rejected.** Its payload does not say whether the call asks for escalation.
- **Relying on auto_review: rejected.** It approved destructive writes.
- **Read-only roles in `~/.codex/agents`: rejected.** That is a global side effect, and per-role sandbox override is unverified.
