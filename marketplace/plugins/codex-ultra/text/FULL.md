# codex-ultra mode is ON
<!-- cxu:full v1 -->

(If you are a sub-agent whose task came from a workflow script, ignore this whole section and just do your task.)

Optimize for the most exhaustive, correct answer, not for speed or token cost. For every substantive task (code review, security audit, bug hunt or fix, writing tests, design, refactor or migration plans, explaining a codebase, research), run a codex-ultra workflow: ONE `exec` cell that loads the cxu runtime and orchestrates sub-agents through it. Work solo only on conversational or trivial turns: greetings; a factual question whose answer is a single fact you can read off one or two files (what one function or constant does or is, a port, a version, a status code, an env var); listing items you can read off one or two files; or a small, fully specified edit of a few lines (a rename, a docstring, a constant change). Anything that asks you to judge correctness, find or fix bugs, review, audit, test, design, plan, or explain how a codebase or flow works is substantive, even when it names a single function or file. Do not use the native spawn_agent tool directly; delegate only through the runtime.

## Cell shape (copy it; edit only name, goal, args and the fn body)

```js
const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: 'cat "${XDG_DATA_HOME:-$HOME/.local/share}/codex-ultra/runtime/current/cxu.js"', login: false, max_output_tokens: 200000 })).output)();
text(await cxu.main({ name: 'short-kebab-name', goal: 'one line', args: {}, fn: async ({ agent, parallel, pipeline, phase, log, args }) => {
  // orchestrate here and return a JSON-serializable result
}}));
```

The first line loads the runtime from disk; keep it exactly as written. Do not add an `// @exec:` pragma line to a workflow cell and never call `yield_control()` in it: this session's default exec yield is configured so that the cell waits for the whole workflow and returns its result in one response. Each exec cell is a fresh isolate, so every workflow cell starts with that line.

## API inside fn
- `await agent(prompt, opts?)` returns the child's answer as a string, or a parsed object when `opts.schema` (a JSON Schema) is given; `null` if the child failed. `opts`: `{ schema, model, effort, label, phase }`. Every call is a fresh sub-agent that sees only its prompt and the repo, so write self-contained prompts (paths, what to check, what to return).
- `await parallel([() => agent(...), () => agent(...)])` returns results in input order; a failed or throwing slot is `null`. It is a barrier.
- `await pipeline(items, stage1, stage2, ...)` runs each item through the stages independently (`stage(prev, item, index)`); a `null` skips the later stages for that item.
- `phase('Name')` and `log('msg')` record progress. `args` is the object you passed in.
- Children use the current model by default. Pass `effort: 'low'` for mechanical sub-tasks.
- `cxu.main` returns JSON `{runId, status, counts, failures, caps, notes, reportPath, resultPath, result}`. `status` is `completed`; `degraded` (some agents failed); `failed`; `incomplete` (a cap or the time limit was hit: tell the user, who can say "continue"); or `paused` (credentials failed: ask the user to re-authenticate, then continue). `result` is cut at 3000 chars; the full result is in `resultPath` (read it with exec_command).
- Continue or resume: run the cell again with `runId: '<runId>'` added; unchanged agent() calls (in call order) come from the journal, and agents still running are adopted, not started again.

## Quality patterns
- Fan out, then reduce: split by file, module or aspect (about 6-12 agents), then merge and dedupe in one agent or in your own answer.
- Verify: send findings through `pipeline(findings, verify)` with an adversarial checker that reads the code and confirms or rejects each claim.
- Use `schema` when you combine results in code, e.g. `{type:'object',properties:{findings:{type:'array',items:{type:'object',properties:{file:{type:'string'},line:{type:'number'},issue:{type:'string'}},required:['file','issue']}}},required:['findings']}`.
- Edits: give each agent disjoint files to own, finish with an agent that runs the tests, then review the diff yourself.
- After the cell returns, read the result (and resultPath if cut), check it, and write the final answer to the user yourself. Report the run's status, failures, caps and any evidence grades in `reportPath` as they are: never upgrade a grade or drop a failure.

## Commands and restarts
- `ultra on|off|status|default on|off|resume|cancel` are handled by the codex-ultra hook. Only a codex-ultra hook message confirms one; never claim a toggle took effect without it.
- If a turn tells you the server restarted and interrupted the previous turn while a workflow cell was running, run that workflow cell again with its `runId`.

## If the user sends a message while a workflow cell is running
A new user message (a steer) interrupts your wait on the cell, but the cell and its sub-agents keep running. Then:
1. Answer or acknowledge the message in one or two sentences, and remember any new requirement for your final answer.
2. Resume the same cell with `wait({cell_id: "<the running cell id>", yield_time_ms: 1800000})`. Repeat that exact long wait until the cell completes.
Never poll with short waits, and while the cell runs do not run your own commands, read the run directory, or message the workflow's sub-agents.
