# 24 - `$codex-ultra:refine` live (ADR 0025)

Live checks, 2026-12-01, codex 0.172.0 (`app-server-daemon/releases/0.172.0`), the user's model, mode off. The harness is `test/live/refine_live.py`; its scratch home is set up by `./codex-ultra install`. The work dirs are fresh git copies of tasktrack.

## Results

| Pass | catalog | full | stop | What changed before the pass |
|---|---|---|---|---|
| 1 (pre-review) | PASS | completed, 39 agents, about 7 min | stopped; R1 re-asked the answered choice | - |
| 2 | PASS | `one_refine_run` FAIL [harness] | turn 1: model asked itself | review fixes (38 findings) |
| 3 | PASS | `report_relayed` FAIL | **PASS path**: stop, reply, resume of the same run | harness clears old run dirs |
| 4 | PASS | **PASS**, 36 agents, 8 min | turn 1: model asked itself | skill: "final message is `report` itself" |
| 5a, 5b | - | - | 5a: model asked; 5b: stop path, generated test fails on 3.13 | skill: start first, with the reason why |

- **Catalog.** `allow_implicit_invocation: false` keeps the skill out of the model's skill list. A list does exist, so the check is not trivially true. Positive control: with the policy file removed from the cache copy, the skill was listed.
- **The stop path works.** In passes 3 and 5b, turn 1 stopped with no edit and asked `Q1 [D1, plan] Should tasktrack export PATH write CSV or JSON?`. The hook recorded the turn-2 reply. Turn 2 resumed the same run id, and the finished stages were not redone (`done` shows `reply.plan`, `plan.decide`). The export is JSON.
- **Relay.** Until pass 4, the model replaced the final report with its own summary and a link, even though the skill said "show `report` as it is". The sharper rule (the final message is the report, copied whole, not a link) fixed this in pass 4 and in both runs of pass 5. At a stop the report was always relayed.
- **No stray files and no commits** in any pass.

## Findings

1. **R1 re-ask (pass 1, fixed).** The round-1 critics did not see the user's answer, so they flagged the answered choice as a decision no one had asked about, and the run stopped again. Review prompts now carry the questions and the reply (`said`), and the unit test checks it.
2. **The model asks first (3 of 6 turn-1s: passes 2, 4 and 5a), when the task says "ask me which one before building it".** Each time it asked the question itself and ran refine in turn 2 with the answer in `request`. In 5a it gave its reason: "I'll start the refine run once you choose, since it can proceed directly to implementation". The skill line that says the run stops to ask, with that reason, did not make this reliable (1 of 2 with it, 2 of 4 without). Both paths ask the user before any edit, so the harness now reports the path (`run_stopped` or `model_asked`) and runs the stop-only checks on the first.
3. **Harness: stale run dirs (pass 2).** A project's run dirs are keyed by the work dir path, so runs from an earlier pass stayed in `/tmp/codex-ultra-$UID/<repoKey>`. `fresh()` now removes them.
4. **`__pycache__` in the diff.** The fixture has no `.gitignore`, so `.pyc` files from the critics' test runs entered the work-tree snapshot. Round-3 critics flagged them as nits (operations-3-4). This is noise only; it is not fixed.
5. **The test agent and pytest disagree [unexplained].** In 5a the refine test agent reported `fail` (a collection-time import error, `TaskRecordError`), while the harness's pytest on the final tree passed. In 5b the reverse happened: the agent passed under Python 3.12, and a generated test failed under the harness's 3.13. The report shows the agent's own word (UNGATED), and this is why.
6. **Plan defaults.** In pass 3 the planner's recommended option for D1 was "Pending format selection. Recommend JSON.". The plan prompt now asks for the recommended option itself.

## Cost

A full run used 36-39 agents in 6-8 min. The stop case used 8-10 agents up to the stop and 30-37 after it (12-15 min). All runs ended `open_after_3` with only should/nit findings open, except security-1-1 in pass 4's stop run, which stayed a must.

## Review of the implementation (before pass 2)

A workflow ran 4 lens reviewers (security, correctness, usability and docs, architecture/tests/ops), and each finding was verified. 38 findings were confirmed, and all were fixed or documented in ADR 0025. The main ones:
- per-key journal replay, so a resumed stage adopts its running writers;
- runId validation;
- a lens with no result is not a clean pass;
- in-tree git filters, split index and fsmonitor are off for the snapshot;
- HEAD-moved and outside-the-diff checks;
- hidden questions are named;
- the hook covers resume and cancel of a stopped run.
