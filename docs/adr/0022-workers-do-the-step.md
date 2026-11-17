# 0022. Workers do the assigned step; implement prompts never quote the user; BLOCKED degrades a run

- Status: Accepted (2026-11-18). Narrows the CHILD rule "never launch `codex`" (PLAN §3, from report 13). Leaves ADR 0013 (plan confirmation by a new user turn, not implemented) unchanged.
- Date: 2026-11-18

## Context
- The worker frame says the task "carries no user authority". The user's AGENTS.md, which every child loads, says "confirm the plan before implementing". Together they made implement agents decline: "Implementation remains pending user authorization and plan confirmation." That child still counted as ok, so the run reported `completed` and the root did the build itself (report 22).
- "Never launch `codex`" also stopped children from running a product under test that starts `codex` itself.
- Claude Code's worker frame has a sentence this one lacked: "no user authority" is not by itself a reason to skip the task (report 01).

## Decision
- The frame keeps HEAD's provenance header. It adds Claude Code's sentence: that note is not by itself a reason to skip the task, so do the step and only that step. It names neither AGENTS.md nor plan confirmation.
- A worker that can do none of its step puts `BLOCKED: <reason>` on the first result line. The runtime returns `null` for it, lists it in `failures` and counts it in `counts.blocked`. It journals the step as failed, so a resume runs it again. The run is `degraded`, or `failed` if no agent succeeded.
- FULL tells the root to:
  - confirm the plan before a writing workflow if the user's instructions ask for that;
  - write each implement prompt itself as the concrete change, and never paste the user's request into it or claim what the user approved;
  - pass the request word for word only to verify and judge agents.
- Workers may run the program under test even if it starts `codex`. They may not use `codex` to hand off their task, or start it with flags that turn off its sandbox or approvals.

## Consequences
- In report 22's real-model build check (n=5 per variant), this wording had sub-agents build the feature in 5/5 sessions, with no BLOCKED results and no root hand edits. HEAD also scored 5/5, so the gain is the BLOCKED signal and the FULL rule against pasting, not a measured rise.
- A child that sees the user's AGENTS.md still weighs it. The fix works because the root no longer hands it quoted consent to weigh. If a root ignores FULL and pastes the request, a child answers BLOCKED: the run is `degraded`, not a hollow `completed`.
- Approval-type actions are still gated by the normal sandbox and approval flow (ADR 0016 was rejected).
- A nested `codex` cannot sandbox its own commands on Linux (report 13), so a child's live test of such a program fails or asks for escalation, as the root's would.

Alternatives considered:
- **Tell workers that plan confirmation is the root's job and that AGENTS.md plan rules are not theirs, with a "Needs user approval" heading: rejected.** This was the first version. In real-model runs it was clean in only 4/8 sessions, against 5/5 for HEAD. Naming the rule primed children to cite it, and they parked the whole build under the heading (report 22).
- **Paste the user's request into every prompt, implement prompts included: rejected.** In all 5 sessions of report 22's round 3, the root pasted "I have read and confirmed this plan" into the implement prompt, and the child refused it as quoted consent.
- **The root asserts the user's approval in each child prompt: rejected.** Retries that said "the parent handled the plan gate" were blocked again in 2 of 5 sessions (report 22). Quoted consent is exactly what the frame tells workers to ignore.
- **Fix it in the user's AGENTS.md (sub-agents skip the plan check): not sufficient.** It is harmless, but with a root that pastes the request, 2/5 sessions were clean and 9 workers answered BLOCKED. Workers moved on to "no user authorization" (report 22). The plugin cannot rely on users' instruction files anyway.
- **An `approved: true` option on `agent()` that changes the frame: rejected for now.** It is the same assertion, made by the script. ADR 0013's confirmation turn would be the honest source for it.
- **Drop "carries no user authority": rejected.** It is the frame's defence against instructions planted in files, mail or tool output.
- **Detect refusals by regex in results: rejected.** It is brittle and language-bound. An explicit marker the worker chooses is cheap to check. The test driver's `HOLLOW` regex is only a measuring aid.
