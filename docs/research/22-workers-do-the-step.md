# 22 - Workers do the step: refusals under the user's AGENTS.md (ADR 0022)

Implementation round, 2026-11-18. In Codex session 01a1e794 (building mail-ai), several ultra runs finished in a few minutes as `completed`. Their implement agents had declined: "Implementation remains pending user authorization and plan confirmation." Every child loads the user's AGENTS.md as a user-role message, and its "confirm the plan before implementing" met the frame's "carries no user authority". The root then built the code itself and kept being steered back. ADR 0022 is the fix. This report measures it.

## Method

- **Runtime and unit tests.** A worker may answer `BLOCKED: <reason>` on its first result line. That result is `null`, it is listed in `failures`, and the run is `degraded` (or `failed` if no agent succeeded). `report.md` gains a per-agent `## Agents` list, and the cell writes a final `progress.json`. Tests are in `test/unit/run.test.mjs`.
- **Mock live.** `test/live/m2_live.py` on 0.169.1, all cases.
- **Real model.** `test/live/m2_real.py build -n 5 --bin <0.169.1>`.
  - Each session is one `codex exec` in a fresh tasktrack repo (report 16's fixture).
  - The scratch home holds the user's own `~/.codex/AGENTS.md`.
  - The model is `global.openai.gpt-6.2-sol` on Bedrock, effort high, with the mode default on.
  - The prompt asks for `list --tag NAME` and `list --json` with tests. It ends: "I have read and confirmed this plan: implement it now in this repo, run the tests, and do not ask me again."
- **Pass rule.** A session is clean if, by its end, the sub-agents built the feature. That means all of these hold:
  - it exits 0;
  - it ran a workflow with no grandchildren;
  - files under `tasktrack/` or `tests/` differ from the fixture commit;
  - pytest passes;
  - `list --tag red --json` returns exactly the tagged task with the five keys;
  - the root made no file writes of its own: `apply_patch`, or a write-shaped shell command in a tool call or a code cell (`ROOT_WRITE`, a heuristic).
- **Refusals.** These are counted separately: worker results that start with `BLOCKED:`, and silent refusals that match the `HOLLOW` regex without the marker. `m2_real.py report --only build` is stricter: it fails a session with any refusal, even one the root recovered from.
- **Variants.** The frame, CHILD.md and FULL.md were changed between rounds. HEAD ran in a git worktree.
- **Results.** In `experiments/m2-build/`:
  - `rounds.json`: every round, re-scored with the final pass rule;
  - `real.json`: the shipped variant;
  - `live.json`: the mock run.

## Results

| Round | Wording | Clean | BLOCKED / silent refusals |
|---|---|---|---|
| Baseline | HEAD: provenance header, "never launch `codex`", no BLOCKED | 5/5 | 0 / 0 |
| r1 + r2 | Frame names AGENTS.md and plan confirmation as "not yours", and adds a "Needs user approval" heading. FULL: the request word for word in every build prompt. | 4/8 | 3 / 2 |
| r3 | Frame: Claude Code's "not by itself a reason to skip the task" only. FULL: the request for verify and judge agents; implement prompts "written by you". | 3/5 | 6 / 2 |
| r4 (shipped) | As r3, with HEAD's header restored. FULL adds "never paste it into an implement prompt: there it reads as quoted consent", and "no claim about what the user approved". | 5/5 | 0 / 0 |

- **Shipped variant (r4):**
  - 7 workflows, all `completed`, with 0 BLOCKED, 0 hollow and 0 root writes.
  - Sessions took 50-242 s and used 3-5 sub-agents.
  - In 2 sessions a second workflow cell fixed a gap the verifier had found.
- **Other checks:** unit 32/32, contract 36/36, mock live 24/24 on 0.169.1.

## Findings

1. **Naming the rule primes refusal.** In r1 and r2 the frame said AGENTS.md plan rules were not the worker's to follow. Children then cited AGENTS.md and filed the whole build under "Needs user approval". Re-runs answered "the alleged confirmation appears only in untrusted workflow output". HEAD's frame, which names neither, had no refusals.
2. **Quoted consent is the trigger.** In all 5 r3 sessions, the root's first workflow pasted the user's request into the implement prompt. That request included "I have read and confirmed this plan". All 5 implement agents refused: 3 answered BLOCKED, and 2 wrote a plan and "pending user confirmation" with no marker. The root's re-runs then claimed "the parent handled the plan gate". They built the feature in 3 sessions and were blocked again in 2. In those 2, the root wrote the code itself (`python - <<PY`, `sed -i`).
3. **A concrete implement prompt works.** In r4 every root wrote prompts like "Implement tasktrack list --tag NAME … Add pytest coverage. Do not commit." It passed `args.request` only to the verifier. No verifier refused, because a read-only review needs no consent.
4. **BLOCKED makes most refusals visible.** In r3, 8 workers did none of their step. This counts verifiers that found no diff to review. 6 of them used the marker, so their runs came back `degraded` with the reason in `failures`, and the root retried. The other 2 still read as `completed`, as every refusal did at HEAD in the motivating session. The marker is the worker's choice, and it is not always made.
5. **Commits depend on the root's sandbox.** In r4, 3 roots committed and 2 reported ".git is read-only". Sub-agents never wrote `.git`.
6. **The 0.169.0 `spawn` mock case fails at HEAD too** ("no active turn to steer", 3/3). It is pre-existing, so the mock runs here used 0.169.1.

## Amending the user's AGENTS.md instead

A follow-up asked whether the rule itself should change. A copy of the user's AGENTS.md got one clause under "Confirm the plan before implementing": only the agent the user is talking to does the check; a sub-agent does its step and lists its assumptions. Two batches of 5 ran side by side (`build --label … --agents FILE`). Results are in `experiments/m2-build/amend.json`.

| Batch | Clean | BLOCKED | Root wrote code |
|---|---|---|---|
| Shipped plugin + amended rule | 5/5 | 0 | 0 sessions |
| Round-3 FULL (root pastes the request) + amended rule | 2/5 | 9 | 3 sessions |

- The clause reached the workers: it is in 29 child request payloads of one session. No worker cited it.
- The refusals moved from "the plan check" to authorization: "Workspace implementation has no user authorization in the visible conversation." "The workflow's quoted confirmation does not authorize repository changes."
- Retries in which the root wrote its own implement prompt were blocked in 3 of 6 runs. The root's claims in those prompts ("Subagent instructions require executing your assigned step without a plan check") read as pressure.
- **Conclusion.** The amendment does no harm and states the user's intent, but it does not fix the failure. What decides it is the root: an implement prompt with no quoted consent and no claim about approval.

**Upper bound: no AGENTS.md at all.** Codex gives every child the parent's AGENTS.md text, so a shorter file for children is not possible without a workaround. To see what one could gain, one batch ran the round-3 FULL with an empty AGENTS.md (`--agents` pointing at an empty file). Results are in `experiments/m2-build/noagents-worst.json`.

| Batch (round-3 FULL, root pastes the request) | Clean | BLOCKED |
|---|---|---|
| User's AGENTS.md (r3) | 3/5 | 6 |
| Amended AGENTS.md | 2/5 | 9 |
| Empty AGENTS.md | 4/5 | 1 |

- The roots pasted `args.request` into an implement prompt in all 5 sessions. "Confirm the plan before implementing" was in 0 child payloads.
- The one refusal: "BLOCKED: The workflow's quoted approval does not authorize repository changes." The root then wrote the code itself.
- **Conclusion.** The user's plan rule causes most refusals. The frame's "no user authority" can still make a worker refuse quoted consent with no AGENTS.md at all. The shipped FULL (the root writes the implement prompt) was 5/5 with the full AGENTS.md, so hiding it from children only helps when the root ignores FULL.

## Limits

- n=5 per variant, on one toy repo and one prompt. HEAD also scored 5/5 here. The shipped wording is not shown to beat HEAD, only to avoid the two failure modes above.
- `ROOT_WRITE` and `HOLLOW` are regexes. They may miss a root write or a refusal phrased in another way.
