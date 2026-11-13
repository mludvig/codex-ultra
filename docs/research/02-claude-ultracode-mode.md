# 02 — Claude Code "ultracode" mode: how it is switched on, and what it changes

Scope: Claude Code **2.1.323** (`claude-aws --version` → `2.1.323 (Claude Code)`), Bedrock backend,
models `global.anthropic.claude-opus-5-5` (default), `…haiku-5-5` and `…sonnet-4-6`. This report
covers the *mode* itself: how it turns on and off, how it is gated, what it injects into model
context, the teaching text it relies on, and related `ultra*` features. The Workflow runtime
(`agent()/parallel()/pipeline()`, journal, resume) is covered in `01-claude-workflow-runtime.md`
and is only summarised here.

Evidence markers: **[verified-experiment]** = shown by a live `claude-aws` run (command and output
in §6); **[verified-source]** = read from string literals in the Bun-compiled binary (strings dump
`/tmp/cxu-research/cc-strings.txt`, cited by the offset `@N` and a grep-able snippet);
**[inferred]** = deduced but not directly observed. `expN` runs are in §6. `vN` runs and the
interactive re-runs come from the adversarial verification pass at the end of this report.

---

## 1. TL;DR

- **Ultracode is a prompt-level mode, not a new runtime.** It is one session boolean
  (`AppState.ultracode`). It does nothing unless dynamic workflows are enabled *and* the model
  supports `xhigh` effort. When it is active, three things change in what the model sees: (1) a short
  reminder message ("Ultracode is on: …"), (2) a one-time auto-load of the bundled
  `workflow-authoring` skill (16,995 chars), and (3) later reminders: a "sparse" one at intervals
  and an "off" one when it is turned off. The system prompt and the Workflow tool description are
  **byte-identical** with the mode on and off. [verified-experiment]
- **Main thread only.** The reminders and the skill auto-load are produced only when there is no
  `agentId` (`Ne=!n.agentId`). An Agent-tool subagent spawned from an ultracode session got no
  reminder, no skill, and no `Workflow` tool. Workflow agents also get no enter marker.
  [verified-experiment v14 + verified-source]
- **How to turn it on:** `--settings '{"ultracode":true}'`, a settings file containing `"ultracode": true`,
  `--effort ultracode` (an alias that is not listed in `--help`), `/effort ultracode [on|off]`
  (interactive, session only), or the SDK / Remote Control control request `apply_flag_settings`
  `{ultracode:bool}` (or `{effortLevel:"ultracode"}`, which also sets `xhigh`). The SDK
  `get_settings` response reports `ultracode` / `ultracodeRequested` / `ultracodeAvailable`.
  [verified-experiment, except Remote Control: verified-source]
- **Mostly separate from the effort level.** `--effort ultracode` also sets effort to `xhigh`. With
  `--settings ultracode:true` plus `--effort low`, the API request still carries `effort:"low"`.
  `/effort ultracode` prints "Effort stays medium.", and the interactive `/effort high` does not turn
  ultracode off. **But** over the SDK, `apply_flag_settings {effortLevel:"high"}` (no `ultracode`
  key) turns ultracode **off**. The next turn gets `ultra_effort_exit`, even when ultracode came from
  `--settings`. The Remote Control handler does the same. [verified-experiment v17/v19–v21;
  Remote Control: verified-source]
- **Not persisted.** The schema says "interactive toggles never persist it". If you resume an
  ultracode session without the flag, the next turn gets the "Ultracode is off" reminder.
  [verified-experiment]
- **Reminder cadence (Oas):** the *full* reminder is sent on the first prompt and whenever the last
  marker in history is not an "enter". A *sparse* reminder is sent once N real user prompts have
  passed since the last enter. N = `CLAUDE_CODE_JUNIPER_SUNDIAL` ?? `Rc()?.tengu_juniper_sundial` ??
  GrowthBook `tengu_juniper_sundial` ?? `10`. The *exit* reminder is sent once, on the first prompt after the
  mode goes off. With N=1, the sparse reminder appeared on turn 3. With the default, it appeared on
  turn 12 (nothing on turns 2–11 or 13). [verified-experiment]
- **The "ultracode" keyword is a separate, one-turn opt-in.** It is honoured only for prompts a
  human typed in the interactive UI. In `-p` it does nothing. It is disabled by
  `workflowKeywordTriggerEnabled:false`, and the UI hint offers `alt+w` to ignore it. It is skipped
  inside backticks, quotes or brackets, as part of a filename (`ultracode.js`), after `/`, and when
  the prompt starts with `/`. Separately, a validator rejects model-proposed labels that spell any
  `ultra*` keyword ("only the user may type them"), and served resume-prompt text containing one is
  rejected. [verified-experiment + verified-source]
- **It changes behaviour.** With the same research prompt, ultracode on led the model to write a
  Workflow script straight away: 5 researchers → 2 lens-diverse refuters per angle → synthesis →
  completeness critic. That is the pedagogy from the authoring reference, and it ran past the
  "under 10 agents" size guideline. With ultracode off, the model answered solo. [verified-experiment,
  one sample each]
- **Effects outside the model's context:** ultracode bypasses the Agent tool's concurrent-subagent
  cap (default 20, `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS`) and hides the "Large workflow" footer
  warning. Both are runtime-only. [cap bypass: verified-experiment v15/v16; footer: verified-source]
- **Related `ultra*` keywords:** `ultrathink` (a plain regex, not the `Zi` matcher) adds a reminder
  on any prompt, including `-p`. A separate one-turn boost to xhigh applies only to human-typed
  prompts on models where `ultrathinkAvailable` holds. It was not observed on Bedrock Opus 5.5.
  `ultraplan` (`Zi` matcher) launches a cloud planning session. The `ultrareview` keyword (`Zi`
  matcher) only shows a UI hint to run `/code-review ultra`. The cloud review itself is
  `/code-review ultra`, `/ultrareview`, or the `claude ultrareview` subcommand. [verified-source;
  ultrathink reminder and no boost: verified-experiment v8 + interactive; subcommand: `--help`]

---

## 2. Detailed findings

### 2.1 State model and gating

- Mode state is `AppState.ultracode` (boolean). "Active" is computed per turn:
  `function T$(e){return Bm()&&(e===void 0||Ve(e))}function qg(e,n){return e===!0&&T$(n)}` (@26520944).
  `Bm()` means "dynamic workflows enabled" and `Ve` = `S4e` means "model supports xhigh effort".
  [verified-source]
- `S4e` returns false for `claude-3-*`, `claude-opus-4-0/4-1/4-5/4-6`, `claude-sonnet-4-0/4-5/4-6` and
  `claude-haiku-4-5`, and true for `claude-mythos-5` and for models whose capability table lists
  `xhigh` (@26520303). [verified-source]
  - Tested: `--model haiku`, which resolved to `global.anthropic.claude-haiku-5-5`, had ultracode
    active. `--model global.anthropic.claude-sonnet-4-6 --settings '{"ultracode":true}'` was
    silently inert: no reminder, no skill, but the Workflow tool was still present (exp12–14).
    [verified-experiment]
- `Bm()` is `bBs()===void 0`. Workflows can be disabled through managed settings, org policy
  `allow_workflows`, `enableWorkflows`, `CLAUDE_CODE_DISABLE_WORKFLOWS`, `CLAUDE_CODE_WORKFLOWS`, or
  GrowthBook `tengu_workflows_enabled` (default `!0`) (@26497837). [verified-source]
  - Tested: `--settings '{"ultracode":true,"enableWorkflows":false}'` removed the `Workflow` tool
    (11 tools instead of 12), and ultracode was inert (exp18). [verified-experiment]
- **SDK `get_settings` exposes the gate** (schema @24514328, handler @64148317:
  `ultracode:qg(ye.ultracode,Oe),ultracodeRequested:ye.ultracode===!0,ultracodeAvailable:T$(Oe),ultrathinkAvailable:pve(Oe,Nl(ye))`).
  The schema says hosts "should offer an Ultracode control only while" `ultracodeAvailable` is true.
  Live results [verified-experiment]: Opus 5.5 → `ultracode:true, ultracodeRequested:true,
  ultracodeAvailable:true, ultrathinkAvailable:false` (v10). Sonnet 4.6 (v11) and
  `enableWorkflows:false` (v12) → `ultracode:false, ultracodeRequested:true, ultracodeAvailable:false`.
- Settings-schema descriptions (@22409257, @22380243), verbatim [verified-source]:
  - `ultracode`: *"Enable ultracode for the session: standing dynamic-workflow orchestration at any effort level. Session-scoped — typically provided via --settings or the apply_flag_settings control request; interactive toggles never persist it. Requires workflows to be enabled and a model that supports ultracode."*
  - `workflowKeywordTriggerEnabled`: *'Enable the "ultracode" keyword trigger: including the keyword in a prompt opts that turn into the Workflow tool. Set to false to disable the trigger. Default: true.'*

### 2.2 Ways to enable and disable

| Path | Effect | Evidence |
|---|---|---|
| `--settings '{"ultracode":true}'` | On for the session; effort unchanged | exp1, exp5 [verified-experiment] |
| `"ultracode": true` in a settings file (tested in project `.claude/settings.json`) | On. `Yjt(e){return bt().ultracode===!0\|\|eIe(e)==="ultracode"}` reads the merged settings | exp17 [verified-experiment], @26523649 [verified-source] |
| `--effort ultracode` | On, and effort becomes `xhigh`: `var Se={med:"medium"},ve={ultracode:"xhigh"}` | exp4 (`output_config {"effort":"xhigh"}`) [verified-experiment]; `--help` lists only `(low, medium, high, xhigh, max)` |
| `--effort ultracode` on a non-xhigh model (sonnet-4-6) | Ultracode not active; effort clamped to `high` | exp15, v22 [verified-experiment] |
| `/effort ultracode` / `/effort ultracode on` | On for this session only. Prints `Ultracode on (this session only): dynamic workflows on every task. Effort stays medium.` | exp16 [verified-experiment] |
| `/effort ultracode off` | Off. Prints `Ultracode off. Effort stays high.`; the next prompt gets the exit reminder | exp16 [verified-experiment] |
| `/effort <level>` (interactive) | Does **not** clear ultracode. The status line went `◐ medium · ultracode` → `● high · ultracode` after a "Change effort level?" confirm dialog | exp16, re-run in the verification pass [verified-experiment] |
| Help text for `/effort` | `Ultracode (any effort level, this session only):` / `- ultracode [on\|off]: ` / `dynamic workflows on every task`. Errors: `Ultracode needs dynamic workflows enabled (see /config).`, `Ultracode isn't available on <model>` | @18190754–@18191972 (string occurs twice in dump) [verified-source] |
| SDK / `-p --input-format stream-json` control request `{"type":"control_request","request":{"subtype":"apply_flag_settings","settings":{"ultracode":false}}}` | Toggles mid-session (`Idi` handler @63162221); next turn gets exit, then full after re-enable | exp10, v10 [verified-experiment] |
| SDK `apply_flag_settings {"effortLevel":"ultracode"}` | On, and effort `xhigh` (`get_settings`: `effort:"xhigh"`, `ultracode:true`) | v17 [verified-experiment] |
| SDK `apply_flag_settings {"effortLevel":"<level>"}` **without** an `ultracode` key | **Turns ultracode off**, even when it came from `--settings` (the flag layer still shows `ultracode:true`). The next turn gets `ultra_effort_exit`. Source `Idi` @63162035: `let I=s??(M\|\|(ONr(n.model,C,r)?!1:void 0))` | v17, v19, v20, v21 [verified-experiment] + [verified-source] |
| SDK `apply_flag_settings {"ultracode":true}` on an unsupported model (sonnet-4-6) | Returns `success`, but `get_settings` shows `ultracode:false, ultracodeAvailable:false`. Silent, not refused | v18 [verified-experiment] |
| Remote Control bridge `apply_flag_settings` (`Ggr`, @42253070) | Allowed keys `$e=new Set(["effortLevel","ultracode"])` (@27431588). Refused with `apply_flag_settings: ultracode is not available for this session (… does not support it / dynamic workflows are off)`, or `effort changes over Remote Control are turned off`. An effort change also clears ultracode (`else if(u&&i.ultracode)i={...i,ultracode:!1}`). Reports `is_ultracode_active` session metadata (@31843469) | [verified-source] (not tested: no claude.ai Remote Control on Bedrock) |
| Prompt keyword `ultracode` | **One turn only**: attaches `workflow_keyword_request` and auto-loads the skill. Does not set the mode. `alt+w` before submit shows `Ultracode keyword ignored for this prompt · alt+w to undo`, and nothing is attached | exp16, re-run in the verification pass [verified-experiment] |
| `workflowKeywordTriggerEnabled:false` | Keyword ignored (no UI hint, no attachment) | exp16b, re-run in the verification pass [verified-experiment] |
| Persistence / resume | Not persisted. `--resume` without the flag → `ultra_effort_exit` on the next turn. `--resume` with the flag → no new reminder (the earlier enter is still in history) | exp4-resume, exp1-resume [verified-experiment] |

### 2.3 What changes in the model's context

**Unchanged** [verified-experiment, exp1 vs exp2]:
- The system prompt: a diff of the `api-request-shape` system blocks differed only in the memory
  directory path.
- The Workflow tool description: `diff wfdesc-off.txt wfdesc-on.txt` → `IDENTICAL`. That
  description already contains the opt-in rule that ultracode satisfies (verbatim):

  > ONLY call this tool when the user has explicitly opted into multi-agent orchestration. Workflows can spawn dozens of agents and consume a large amount of tokens; the user must request that scale, not have it inferred. Explicit opt-in means one of:
  > - The user included the keyword "ultracode" in their prompt (you'll see a message from the system confirming it).
  > - Ultracode is on for the session (a message from the system confirms it) — see **Ultracode** in the workflow authoring reference.
  > - The user directly asked you to run a workflow or use multi-agent orchestration in their own words ("use a workflow", "run a workflow", "fan out agents", "orchestrate this with subagents"). The ask must be in the user's words — a task that would merely benefit from a workflow does not count.
  > - The user invoked a skill or slash command whose instructions tell you to call Workflow.
  > - The user asked you to run a specific named or saved workflow.
  >
  > For any other task — even one that would clearly benefit from parallelism — do NOT call this tool. Use the Agent tool (if available) for individual subagents, or briefly describe what a multi-agent workflow could do and how much it would roughly cost, and ask the user whether to run it. Mention they can ask for one with "use a workflow" in a future message to skip the ask.
  > …
  > Before writing a script, load the `workflow-authoring` skill — the workflow authoring reference: script API and gotchas, resume, the **Ultracode** section, quality patterns, worked examples.
  >
  > This session has the default workflow size guideline: medium — keep workflows under 10 agents. This is a guideline, not a hard limit — follow it unless the user's prompt calls for a different scale. The user can raise or remove it with "Dynamic workflow size" in /config.

  (On models without system turns, a variant `lia` @27669581 says "(a system-reminder confirms it)"
  and "(you'll see a system-reminder confirming it)" instead. This was seen live on sonnet-4-6:
  Workflow description sha256 prefix `78a113f0d17e1f4b` vs `2d6f1471a1e6603e` on Opus 5.5, and the
  diff is exactly those phrases. On that model, meta context arrives as `<system-reminder>` text
  inside user messages.) [verified-source + verified-experiment v6]

**Added** (attachment producers @35734546, renderers @37561122), verbatim, all confirmed in API request blobs [verified-experiment]:

| Attachment | Rendered text |
|---|---|
| `ultra_effort_enter` / `reminderType:"full"` | `Ultracode is on: optimize for the most exhaustive, correct answer — not the fastest or cheapest. Use the Workflow tool on every substantive task; token cost is not a constraint. See the **Ultracode** section and quality patterns in the workflow authoring reference. Solo only on conversational/trivial turns.` |
| `ultra_effort_enter` / `reminderType:"sparse"` | `Ultracode is still on — use the Workflow tool; see the Ultracode section of the workflow authoring reference.` |
| `ultra_effort_exit` | `Ultracode is off — the Workflow tool's standard opt-in rule applies again.` |
| `workflow_keyword_request` | `The user included the keyword "ultracode", opting this turn into multi-agent orchestration — use the Workflow tool to fulfill the request.` |

- **How it is delivered.** These are `isMeta` messages. On Opus 5.5 they reach the API as
  mid-conversation `role:"system"` messages, not `<system-reminder>` text. On turn 1 they are merged
  into the first system-role message after the environment block (exp1 line 19: 14,620 chars ending
  `…Solo only on conversational/trivial turns.⏎⏎Today's date is 2026-11-13.`). On later turns they
  are a standalone system message (exp10 line 40: 74 chars, the exit text). [verified-experiment]
- **Cadence algorithm** (`function Oas(e,n)` @35753518), verbatim core:
  `if(r){if(s!=="enter")return …[{type:"ultra_effort_enter",reminderType:"full"}];if(h>=las())return …[{type:"ultra_effort_enter",reminderType:"sparse"}];return[]}if(s==="enter")return …[{type:"ultra_effort_exit"}];return[]`.
  Here `s` is the most recent enter/exit marker found by scanning history backwards, and `h` counts
  non-meta, non-command user messages after that marker. The current prompt is not counted, so
  with N=1 the sparse reminder lands on turn 3 (exp11). With the default it lands on turn 12 (v9:
  13 stream-json turns, `{"type":"ultra_effort_enter","reminderType":"sparse"}` only on turn 12)
  [verified-experiment]. After that it recurs every 11 turns [inferred]. Producers run only for
  `isRegularUserPrompt||deliveredTurnStart`, only when `Bm()`, and only on the main thread: they
  sit in `wn=Ne?[…]:[]` with `Ne=!n.agentId`, together with a `workflow_size_guideline_change`
  attachment ("The workflow size guideline for this session changed: …"). `las()` (@35726348):
  `let e=i.CLAUDE_CODE_JUNIPER_SUNDIAL;if(e!==void 0)return e;let n=L5n(Rc()?.tengu_juniper_sundial);if(n!==void 0)return n;let r=L5n(S("tengu_juniper_sundial",null));…return aas.TURNS_BETWEEN_MAINTENANCE`
  (=10). So there is a third override source, `Rc()`, that the original list missed. It is probably
  server-sent client data [inferred: the minified name `Rc` is defined more than once in the dump].
  [verified-source + verified-experiment]
- **Skill auto-load** (`getWorkflowAuthoringAutoloadMessages`, @58511940). This fires when this
  turn's attachments include `workflow_keyword_request` (trigger "keyword") or a *full*
  `ultra_effort_enter` (trigger "ultracode"). It injects two meta user messages:
  `<command-message>workflow-authoring</command-message><command-name>workflow-authoring</command-name><skill-format>true</skill-format>`
  and then the full reference. It is **skipped if the same skill text is already in context**
  (`NQt(...)!==null` → return `[]`). In exp10 (re-enable on turn 4) and exp16 (keyword earlier, then
  `/effort ultracode`) the skill was not injected a second time. [verified-experiment] After
  compaction the enter marker and the skill text are both gone, so you would expect a new full
  reminder plus a re-auto-load [inferred; not tested].
- **Effort:** ultracode does not touch `output_config.effort`. Only the `--effort ultracode` alias
  (and the SDK `effortLevel:"ultracode"`) maps to `xhigh`. [verified-experiment, exp4/exp5, v3/v4]
  The reverse is not true: an SDK or Remote Control effort change *does* clear ultracode (see §2.2).
- **Effects outside the context** [verified-source; cap bypass also verified-experiment]:
  - `function hr(n){let e=Ben();if(n.taskRegistry.getConcurrentSubagents()<e)return;if(S("tengu_amber_kestrel",!1))return;…if(qg(s.ultracode,n.rootToolSurface.mainLoopModel))return;…"Concurrent subagent limit reached. … CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS."}`
    (@41243108): the Agent tool's concurrent-subagent cap (`Ben()` = `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS??sOs`,
    `sOs=20`; GrowthBook `tengu_amber_kestrel` also lifts it) does not apply while ultracode is active.
    Live, with `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=1` and two parallel `Agent` calls: without
    ultracode the second call was refused with `Concurrent subagent limit reached. You can run 1
    subagents at once. …`. With `--settings '{"ultracode":true}'` both returned `Async agent
    launched successfully` (v15/v16).
  - `function JH({scheduledAgents:h,startedAgents:P,totalTokens:D,ultracodeActive:H}){if(H)return;…`
    (@61042836): the "Large workflow · /workflows to stop" footer warning is suppressed. The
    size-*guideline text* in the tool description is **not** removed (see above).
  - UI: a `ultracode` badge on the prompt border and the status line `◐ medium · ultracode · /effort`
    (exp16 screen capture, reproduced). Remote-session metadata `is_ultracode_active`
    (`notifyMetadataChanged`, @31843469).
- **Subagents do not inherit the mode** [verified-experiment v14]. With ultracode on, the model was
  told to call `Agent` once. The subagent transcript (`subagents/agent-*.jsonl`) had 8 tools
  (`Agent, Bash, Edit, Read, Skill, ToolSearch, DeferredToolPlaceholder, Write`), with **no
  `Workflow`**, no ultracode attachment, and no skill (`grep -c -E 'Ultracode|ultra_effort|Workflow authoring reference'`
  → 0). The main transcript had enter full + skill. Workflow-agent transcripts from a real
  ultracode session likewise contain no `ultra_effort_enter`.

### 2.4 The pedagogy: the workflow authoring reference (verbatim excerpts)

The live text came from the exp1 transcript (line 11, 16,995 chars). Load-bearing passages:

> A workflow structures work across many agents — to be comprehensive (decompose and cover in parallel), to be confident (independent perspectives and adversarial checks before committing), or to take on scale one context can't hold (migrations, audits, broad sweeps). The script is where you encode that structure: what fans out, what verifies, what synthesizes.
>
> When you do call it, the right move is often **hybrid**: scout inline first (list the files, find the channels, scope the diff) to discover the work-list, then call Workflow to pipeline over it. You don't need to know the shape before the *task* — only before the *orchestration step*.
>
> Common single-phase workflows you can chain across turns:
> - **Understand** — parallel readers over relevant subsystems → structured map
> - **Design** — judge panel of N independent approaches → scored synthesis
> - **Review** — dimensions → find → adversarially verify (the review-changes example)
> - **Research** — multi-modal sweep → deep-read → synthesize
> - **Migrate** — discover sites → transform each (worktree isolation) → verify
>
> For larger work, run several in sequence — read each result before deciding the next phase. You stay in the loop; each workflow is one well-scoped fan-out.
>
> **Ultracode.** When a system-reminder or a message from the system confirms ultracode is on, that opt-in is standing: author and run a workflow for every substantive task by default. The goal is the most exhaustive, correct answer you can produce — token cost is not a constraint. For multi-phase work (understand → design → implement → review), that often means several workflows in sequence — one per phase — so you stay in the loop between them. The quality patterns below (adversarial verify, multi-modal sweep, completeness critic, loop-until-dry) are the tools; pick what fits the task. Lean toward orchestrating with workflows and adversarially verifying your findings — unless the work is trivial or already verified. Solo only on conversational turns or trivial mechanical edits. When a reminder says ultracode is off, revert to the opt-in rule in the Workflow tool description.

Caps (verbatim):

> Concurrent agent() calls are capped at min(16, available CPUs - 2) per workflow — excess calls queue and run as slots free up. You can still pass 100 items to parallel()/pipeline() and they all complete; only ~10 run at any moment. Total agent count across a workflow's lifetime is capped at 1000 — a runaway-loop backstop set far above any real workflow. A single parallel()/pipeline() call accepts at most 4096 items; passing more is an explicit error, not a silent truncation.

Composed example (verbatim):

```js
  const seen = new Set(), confirmed = []
  let dry = 0
  while (dry < 2) {                                              // loop-until-dry
    const found = (await parallel(FINDERS.map(f => () =>          // barrier: collect all finders this round
      agent(f.prompt, {phase: 'Find', schema: BUGS})))).filter(Boolean).flatMap(r => r.bugs)
    const fresh = found.filter(b => !seen.has(key(b)))           // dedup vs ALL seen — plain code, not an agent
    if (!fresh.length) { dry++; continue }
    dry = 0; fresh.forEach(b => seen.add(key(b)))
    const judged = await parallel(fresh.map(b => () =>           // every fresh bug judged concurrently...
      parallel(['correctness','security','repro'].map(lens => () =>   // ...each by 3 distinct lenses
        agent(`Judge "${b.desc}" via the ${lens} lens — real?`, {phase: 'Verify', schema: VERDICT})))
        .then(vs => ({ b, real: vs.filter(Boolean).filter(v => v.real).length >= 2 }))))
    confirmed.push(...judged.filter(v => v.real).map(v => v.b))
  }
  return confirmed
  // dedup vs `seen`, NOT `confirmed` — else judge-rejected findings reappear every round and it never converges.
```

Quality patterns (verbatim):

> Quality patterns — common shapes; pick by task and compose freely:
> - Adversarial verify: spawn N independent skeptics per finding, each prompted to REFUTE. Kill if ≥majority refute. Prevents plausible-but-wrong findings from surviving.
>     const votes = await parallel(Array.from({length: 3}, () => () =>
>       agent(`Try to refute: ${claim}. Default to refuted=true if uncertain.`, {schema: VERDICT})))
>     const survives = votes.filter(Boolean).filter(v => !v.refuted).length >= 2
> - Perspective-diverse verify: when a finding can fail in more than one way, give each verifier a distinct lens (correctness, security, perf, does-it-reproduce) instead of N identical refuters — diversity catches failure modes redundancy can't.
> - Judge panel: generate N independent attempts from different angles (e.g. MVP-first, risk-first, user-first), score with parallel judges, synthesize from the winner while grafting the best ideas from runners-up. Beats one-attempt-iterated when the solution space is wide.
> - Loop-until-dry: for unknown-size discovery (bugs, issues, edge cases), keep spawning finders until K consecutive rounds return nothing new. Simple counters (while count < N) miss the tail.
> - Multi-modal sweep: parallel agents each searching a different way (by-container, by-content, by-entity, by-time). Each is blind to what the others surface; useful when one search angle won't find everything.
> - Completeness critic: a final agent that asks "what's missing — modality not run, claim unverified, source unread?" What it finds becomes the next round of work.
> - No silent caps: if a workflow bounds coverage (top-N, no-retry, sampling), `log()` what was dropped — silent truncation reads as "covered everything" when it didn't.
>
> Scale to what the user asked for. "find any bugs" → a few finders, single-vote verify. "thoroughly audit this" or "be comprehensive" → larger finder pool, 3–5 vote adversarial pass, synthesis stage. When unsure, lean toward thoroughness for research/review/audit requests and toward brevity for quick checks.
>
> These patterns aren't exhaustive — compose novel harnesses when the task calls for it (tournament brackets, self-repair loops, staged escalation, whatever fits).
>
> Use this tool for multi-step orchestration where control flow should be deterministic (loops, conditionals, fan-out) rather than model-driven.

The reference also holds the script API (`agent/pipeline/parallel/log/phase/args/budget/workflow`),
the barrier rules ("DEFAULT TO pipeline()", the smell test), the loop-until-count and
loop-until-budget patterns, the `meta` literal rules, the JS-only / no-`Date.now()` rules, and
`## Resume` (`Workflow({scriptPath, resumeFromRunId})`, read `<transcriptDir>/journal.jsonl`). The
full file is reproduced from the transcript at `/tmp/cxu-scratch-ultracode/authoring-ref.txt`; see
report 01 for the runtime.

### 2.5 The keyword trigger and anti-injection

- **Matcher** (`function Zi(e,n)`, @30405616; `TNt(e){return Zi(e,"ultracode")}`) [verified-source]:
  - It returns no match if the prompt starts with `/`.
  - It first collects quoted or bracketed spans using pairs `` ` `` `"` `<…>` (only when `<` is
    followed by a letter or `/`) `{}` `[]` `()` and `'` (only when it is not inside a word).
    Matches inside those spans are ignored.
  - It matches `\bultracode\b` case-insensitively.
  - It rejects a match preceded by `/`, `\` or `-`, a match followed by `/`, `\`, `-` or `?`, and a
    match followed by `.` plus a word character (as in `ultracode.js`).
- **Human-typed only.** The producer is
  `tf("workflow_keyword_request",()=>…k?.isHumanTypedPrompt&&!k.suppressWorkflowKeyword&&Ozn()?Mas(k.preExpansionInput??e):[])`,
  where `isHumanTypedPrompt:R` is computed as `R=Qe&&Wl(ae)&&!Fe` and `Wl(e){return e?.kind==="human"}`
  (@25415881). `Ozn()` = `workflowKeywordTriggerEnabled??!0`. [verified-source] In `-p` the keyword
  did not fire (exp6). Typed interactively, it fired (exp16), and the UI showed
  `Dynamic workflow requested for this turn · alt+w to ignore` before submit. A prompt with
  `` `ultracode` ``, `ultracode.js` and `/ultracode` showed no hint and attached nothing.
  [verified-experiment]
- **Anti-injection rule** (verbatim, the rejection reason of the validator `ra` for model-proposed
  labels, @41464048; also @17668094):
  `"spells ultracode, ultraplan, ultrareview or ultrathink, in any case or width, once blanks and punctuation are left out: they change how a turn runs, and only the user may type them"`.
  Such labels are **rejected**, not rewritten. `function ANt(e){return e.replace(/(ultra)(code|plan|review|think)/gi,"$1-$2")}`
  is used in three places. (a) As a comparison inside that validator. (b) To sanitize widget ids:
  `yHi(e){return Z(ANt(e.replace(/[^\w.-]/g,"")),64)}`. (c) As a check on served resume-prompt text:
  `ANt(t)!==t` → `usage_limit_served_text_rejected`, so that text is dropped, not shown as
  `ultra-code`. [verified-source; corrected in the verification pass]
- **Ignore / undo** [verified-experiment, interactive re-run]: with the keyword typed, the hint reads
  `Dynamic workflow requested for this turn · alt+w to ignore`. Pressing `alt+w` changes it to
  `Ultracode keyword ignored for this prompt · alt+w to undo`, and the submitted turn then has no
  `workflow_keyword_request`. The key name is not a literal; the hint is built from the keybinding
  (`${uu} to ignore`).

### 2.6 Behavioural confirmation

Same prompt, `--permission-mode default` so that a Workflow call is denied in `-p` and recorded in
`permission_denials`:

- **Ultracode on (exp19)** → `num_turns 2`. Its first action was a `Workflow` call whose `meta.phases` were
  `Research` ("5 angle-specific researchers extract claims"), `Verify` ("2 lens-diverse skeptics per
  angle try to refute each claim"), `Synthesize`, and `Critique` ("completeness critic + revision").
  The script used `pipeline(ANGLES, research, (research,a)=>parallel(LENSES.map(...refute...)))`,
  dropped claims both skeptics refuted, and logged the drop counts (the "no silent caps" pattern).
  That is about 18 agents, well past the "under 10 agents" guideline. [verified-experiment; one
  sample per arm, re-read from `/tmp/cxu-scratch-ultracode/exp19/out.json` in the verification pass]
- **Ultracode off (exp20)** → `num_turns 1`, no denials. It answered solo with
  `# Token bucket vs. leaky bucket for an HTTP API gateway …`. [verified-experiment]

### 2.7 Related `ultra*` features and the machinery they share

- **ultrathink**: `function Pas(e){if(!bkt()||!e||!Wya(qH(e)))return[];…[{type:"ultrathink_effort"}]}`,
  where `bkt()` = `!CLAUDE_CODE_DISABLE_ULTRATHINK&&S("tengu_turtle_carbon",!0)` and `Wya` is
  `/\bultrathink\b/i`. The reminder reads: `'The user included the keyword "ultrathink", requesting deeper reasoning on this turn. Reason as thoroughly as the task warrants.'`
  It uses a plain regex, not the quote-aware `Zi`. Unlike the ultracode keyword, it has **no
  human-origin check**: it fired in `-p` (v8). [verified-source + verified-experiment]
  The xhigh boost is a **separate** function, `Uu`. It requires a human origin
  (`Wl(T.origin)&&!T.textNotTyped`), typed ultrathink or composer-enter input, and
  `NNr` = `(typed?gBs:pve)(model,effort)&&v(effort)<v("xhigh")`. Only then does it call
  `setTurnEffort("xhigh")` (`{layer:{kind:"effort",effort:"xhigh"}}`). [verified-source; boost
  **not observed live**: on Bedrock Opus 5.5 `get_settings` reports `ultrathinkAvailable:false`,
  and effort stayed `medium` in `-p` (v8) and `high` when typed interactively]
- **ultraplan**: `vc(e){return Zi(e,"ultraplan")}`. A human-typed keyword (`…&&Wl(ae)&&SFn(ge??ne,r)`)
  shows "This prompt will launch an ultraplan cloud session". It is interactive-only
  (`!n.options.isNonInteractiveSession`) and dispatches `/ultraplan ${PTr(ne)}`. The flow continues
  with `Ultraplan approved — executing in the cloud session. Follow along at: …`. `PTr` rewrites
  `ultraplan` → `plan` in the forwarded prompt. [verified-source]
- **ultrareview**: `rks(e){return Zi(e,"ultrareview")}` is used **only in the prompt-input UI**
  (`Bl=k1()?rks(la):[]`). There it shows the hint "Run /code-review ultra after Claude finishes to
  review these changes in the cloud". The keyword itself does not start a review. The review runs
  via `/code-review ultra`, `/ultrareview`, or the CLI subcommand `ultrareview [options] [target]`:
  "Run a cloud-hosted multi-agent code review of the current branch (or a PR number / base branch)
  and print the findings". Options are `--json`, `--post/--no-post`, `--timeout` (default 45) and
  `--trust-workspace`. [verified-source; subcommand verified via `claude-aws ultrareview --help`]
- **Shared pieces:** the `Zi` quote/path-aware matcher (ultracode/ultraplan/ultrareview, not
  ultrathink), the human-origin check `Wl` (ultracode keyword, ultraplan, the ultrathink *boost*), the
  `ANt` keyword check, the "only the user may type them" validator, UI hints with an `alt+w` ignore/undo
  ("Ultracode keyword ignored for this prompt"), and `tengu_*` telemetry
  (`tengu_workflow_keyword`, `tengu_ultra_effort`, `tengu_workflow_authoring_skill_autoload`).
  [verified-source]

---

## 3. Claim-marker summary

Every claim in §1–§2 carries a marker. Experiments covered all the enable and disable paths except
Remote Control, every reminder text and its cadence (including the default N=10), the skill
auto-load and its dedup, the effort interaction (including SDK effort changes clearing ultracode),
persistence, the model and workflow gating, `get_settings` availability fields, main-thread-only
injection, the concurrency-cap bypass, the keyword rules (positive and negative cases, `alt+w`, and
the disable setting), and the change in model behaviour. Source-only claims: Remote Control
handling, the warning suppression, the GrowthBook / `Rc()` overrides, the ultraplan internals, the
ultrathink xhigh boost (not observed live), and the anti-injection validator / `ANt` uses. Inferred:
the sparse cadence after turn 12 (every 11 turns), what `Rc()` is, and re-auto-load after compaction.

---

## 4. Implications for codex-ultra

1. **Copy the mode as context injection plus a skill. No runtime change is needed for the mode
   itself.** Claude's ultracode is one boolean, four short reminder strings, and one long reference
   document. The orchestration capability (the Workflow tool) is separate and is always present.
   For Codex, this maps to:
   - a mode flag (a file or config key);
   - a `UserPromptSubmit` hook that emits `additionalContext` (Codex supports this:
     `codex-rs/hooks/src/events/user_prompt_submit.rs:119-178`. At
     `codex-rs/hooks/src/engine/discovery.rs:686-692`, `PreToolUse`, `PostToolUse`, `SessionStart`,
     `UserPromptSubmit` and `SubagentStart` get the `additional_context_limit`);
   - a skill that holds the authoring reference.

   The workflow runtime has to come from somewhere else (MCP server or `codex exec` fan-out; see
   reports 01 and 04).
2. **Keep two layers of opt-in.**
   - (a) The tool or skill description carries a strict default ("ONLY call this tool when the user
     has explicitly opted in…").
   - (b) The mode reminder lifts that restriction as a standing opt-in ("Use the Workflow tool on
     every substantive task; token cost is not a constraint… Solo only on conversational/trivial
     turns").

   The exit reminder restores (a). Without an exit message the model keeps orchestrating after the
   user turns the mode off.
3. **Copy the cadence exactly.**
   - Send the full reminder on the first prompt and again after any exit or loss of context.
   - Send the sparse reminder every N≈10 user prompts.
   - Send the exit reminder once.

   The hook can work out "last marker" from its own state file, because Codex hooks do not see
   earlier injected context. Also re-send the full reminder after compaction (Codex `PreCompact`/
   `PostCompact` events exist: `app-server-protocol/src/protocol/v2/hook.rs:20`). Load the
   reference once per context window, not every turn.
4. **Keep the mode separate from effort.** Ultracode does not raise effort; only the shortcut alias
   does. codex-ultra can keep `model_reasoning_effort` independent, or offer an alias that sets both.
   Note that Claude is not fully consistent here: an SDK or Remote Control effort change silently
   clears ultracode, but the interactive `/effort` does not. Pick one rule on purpose.
5. **Port the pedagogy almost verbatim.** It is the real driver of quality. Exp19 shows the model
   picking up research → refute-verify → synthesize → completeness critic as soon as the reference
   is loaded. Adapt only the API names, and keep the anti-patterns and the caps / "no silent caps"
   rules.
6. **Keyword trigger with injection safety.** If codex-ultra offers a one-turn `ultracode` keyword:
   - apply it only to text the human typed, so not to tool output, subagent output or hook text;
   - use the same quote/path-aware matching;
   - defuse the keyword in any model-generated text that gets replayed as user input.

   A `UserPromptSubmit` hook only sees the user prompt, so (a) the origin check comes for free
   [inferred; check against Codex hook input semantics].
7. **Decide on persistence on purpose.** Claude made ultracode session-scoped ("interactive toggles
   never persist it") and resumes into "off". OBJECTIVE.md asks for a standing mode, so codex-ultra
   may want a persistent per-project flag. That is a design choice, and an ADR candidate.
8. **Remove throttles while the mode is on.** Claude bypasses its subagent concurrency cap and the
   size warning, but leaves the size-guideline text in place. The equivalents in Codex (agent/thread
   limits, approval prompts) should be relaxed for codex-ultra sessions [inferred; see report 04 for
   which knobs exist].
9. **Inject into the root thread only.** Claude sends the reminders and the skill only to the main
   thread, and subagents do not even get the `Workflow` tool. That way workers do their own task
   instead of re-orchestrating. A codex-ultra hook should skip subagent/worker threads, for example
   by not acting on `SubagentStart`, or by checking thread identity in the hook input [inferred;
   check the Codex hook payload].

---

## 5. Open questions

- What is the real GrowthBook / `Rc()` value of `tengu_juniper_sundial` (sparse interval)? On this
  Bedrock setup the effective value is 10: the sparse reminder came on turn 12 (v9). First-party
  accounts may differ.
- Is the SDK/Remote Control rule "an effort change clears ultracode" intended? The interactive
  `/effort` path keeps it.
- Under what conditions does the ultrathink xhigh boost fire? It needs `ultrathinkAvailable`, which
  was false on Bedrock Opus 5.5, so it was never observed.
- Behaviour after auto-compaction is untested: whether the full reminder comes back, and whether the
  skill is auto-loaded again.
- The Remote Control `apply_flag_settings` path is untested, because this setup has no claude.ai
  Remote Control on Bedrock.
- The interactive `/effort ultracode` error on a non-xhigh model ("Ultracode isn't available on …")
  was not reproduced.
- Can an SDK/`-p` client mark a prompt as human-typed (so the keyword works headless)? None was found.
- Whether the "under 10 agents" size guideline should coexist with ultracode in codex-ultra. Claude
  keeps both, and the model ignored the guideline in exp19.
- How Codex orders hook-injected `additionalContext` relative to the user prompt, and with which role
  (developer vs user). This affects how strongly the reminder is weighted (for report 04 / a Codex
  experiment).

---

## 6. Experiment log

All runs used `claude-aws` (v2.1.323) from `/tmp/cxu-scratch-ultracode/expN` (each `git init`'d).
Prompts were trivial ("Reply with just the word OK. Do not call any tools.") unless noted. Runs
exp1–15 used the normal config; their transcripts are in
`~/.claude/projects/-tmp-cxu-scratch-ultracode-expN/`. Runs exp16–20 used a scratch config,
`CLAUDE_CONFIG_DIR=/tmp/cxu-scratch-ultracode/cchome`, so that the interactive trust dialog and
`/effort high` wrote only there. Transcripts were parsed with
`/tmp/cxu-scratch-ultracode/tools/{dump,req,wfdesc,sysp}.py` (attachments, `api-request-blob`
role/text, `api-request.params.output_config`, `api-request-shape` tools).

| # | Command (abridged) | Key output |
|---|---|---|
| exp1 | `timeout 300 claude-aws -p "$P" --settings '{"ultracode":true}' --output-format json` | line 9 `ATTACH {"type":"ultra_effort_enter","reminderType":"full"}`; lines 10–11 skill auto-load (16,995 chars); system blob ends `Ultracode is on: …Solo only on conversational/trivial turns.`; `output_config {"effort":"xhigh"}` (user default) |
| exp2 | same, no settings | no ultra attachments; Workflow desc and system prompt identical to exp1 (`diff … && echo IDENTICAL` → `IDENTICAL`) |
| exp3 | `--effort low` | `{"effort":"low"}`, no ultracode |
| exp4 | `--effort ultracode` | enter full + skill; `{"effort":"xhigh"}` |
| exp5 | `--effort low --settings '{"ultracode":true}'` | enter full + skill; `{"effort":"low"}` |
| exp6 | `-p "ultracode test: … reply OK"` | **no** `workflow_keyword_request` (not human-typed) |
| exp7/9 | `` -p 'What does the word `ultracode` mean? …' `` / `-p "Look at ultracode.js later. …"` | no attachment |
| exp8 | keyword + `--settings '{"workflowKeywordTriggerEnabled":false}'` in `-p` | no attachment (not meaningful on its own: `-p` never fires) |
| exp10 | `CLAUDE_CODE_JUNIPER_SUNDIAL=1 drive.py` stream-json: T1, T2, `apply_flag_settings {ultracode:false}`, T3, `{ultracode:true}`, T4 | control responses `{"subtype":"success"}`; T1 enter full + skill; T2 nothing; T3 `ultra_effort_exit` → system msg `Ultracode is off — …`; T4 enter full, **no** second skill load |
| exp11 | `CLAUDE_CODE_JUNIPER_SUNDIAL=1`, `--effort ultracode`, 4 turns | T1 full; T2 none; T3 `{"type":"ultra_effort_enter","reminderType":"sparse"}` → `Ultracode is still on — use the Workflow tool; …`; T4 none |
| exp12/13 | `--model haiku` + `--effort ultracode` / `--settings ultracode:true` | resolved `global.anthropic.claude-haiku-5-5`; active; effort xhigh / medium |
| exp14 | `--model global.anthropic.claude-sonnet-4-6 --settings '{"ultracode":true}'` | **no** enter, **no** skill; Workflow tool still listed; effort medium |
| exp15 | `--model …sonnet-4-6 --effort ultracode` | no enter; effort clamped `high`; Bedrock then rejected the call ("not available on your bedrock deployment"), which is incidental |
| exp16 | tmux interactive (`CLAUDE_CONFIG_DIR=…/cchome claude-aws`): typed `ultracode harness test: …` | UI `Dynamic workflow requested for this turn · alt+w to ignore`; `ATTACH {"type":"workflow_keyword_request"}` + skill; system text `The user included the keyword "ultracode", opting this turn into multi-agent orchestration — use the Workflow tool to fulfill the request.` |
| exp16 cont. | typed `` Second test: what is `ultracode`? Also see ultracode.js and /ultracode. … `` | no hint, no attachment |
| exp16 cont. | `/effort ultracode` → Turn A → `/effort high` → `/effort ultracode off` → Turn C | `Ultracode on (this session only): dynamic workflows on every task. Effort stays medium.`; Turn A: enter full (no re-load of the skill); `/effort high`: "Set effort level to high (saved as your default…)"; `Ultracode off. Effort stays high.`; Turn C: `ultra_effort_exit` |
| exp16b | interactive with `--settings '{"workflowKeywordTriggerEnabled":false}'`, typed keyword | no hint, no attachment |
| exp17 | project `.claude/settings.json` = `{"ultracode":true}` | enter full + skill |
| exp18 | `--settings '{"ultracode":true,"enableWorkflows":false}'` | 11 tools (no `Workflow`), no enter |
| resume | `-p "$P" --resume <exp4 id>` / `--resume <exp1 id> --settings '{"ultracode":true}'` | exp4: `ATTACH {"type":"ultra_effort_exit"}`; exp1: no new reminder |
| exp19/20 | research prompt, `--permission-mode default --max-turns 2 --disallowedTools "Bash Write Edit WebFetch WebSearch"`, with / without `--settings '{"ultracode":true}'` | on: denied `Workflow` call with phases Research/Verify/Synthesize/Critique; off: solo answer, `permission_denials: []` |

Side effects: the session transcripts for exp1–15 are under `~/.claude/projects/-tmp-cxu-scratch-ultracode-*`.
No `~/.claude/*` config was edited. The tmux session was closed.

---

## Verification (adversarial pass)

Fresh re-check of the most load-bearing claims, run on 2026-11-13 against `claude-aws` 2.1.323. Live
runs outrank source reading. Setup: `CLAUDE_CONFIG_DIR=/tmp/cxu-scratch-verify02/cchome`, each run in
its own `git init`'d `/tmp/cxu-scratch-verify02/vN`, `P="Reply with just the word OK. Do not call any tools."`.
Interactive runs used tmux with `CLAUDE_CONFIG_DIR=/tmp/cxu-scratch-verify02/cchome-i` in
`/tmp/cxu-scratch-verify02/i1`. Multi-turn and SDK runs used `/tmp/cxu-scratch-verify02/tools/drive.py`,
which sends stream-json user turns and `apply_flag_settings` / `get_settings` control requests.
Transcripts were parsed with `tools/ana.py`. Source offsets are into `/tmp/cxu-research/cc-strings.txt`.
No `~/.claude` or `~/.codex` config was touched.

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | System prompt and Workflow description are byte-identical with the mode on and off | **confirmed** | v1 `timeout 300 claude-aws -p "$P" --settings '{"ultracode":true}' --output-format json` vs v2 (no settings): system prompts differ only in the memory path (`…-v1` vs `…-v2`); `diff v1.tools.txt v2.tools.txt \| wc -l` → `0`; `cmp v1.wfdesc.txt v2.wfdesc.txt` → identical, sha256 prefix `2d6f1471a1e6603e` on both. The only context difference is the "Ultracode is on: …" text inside the system-role message |
| 2 | The four reminder texts, and delivery as mid-conversation `role:"system"` on Opus 5.5 | **confirmed** | Renderers @37561122–@37561879 match the table verbatim. v1: transcript line 8 `{"type":"ultra_effort_enter","reminderType":"full"}`; `cacheControl` path `messages[1]` has `role:"system"`, ending `…Solo only on conversational/trivial turns.⏎⏎Today's date is 2026-11-13.` v10 exit text and v9 sparse text are also verbatim |
| 3 | Enable paths: `--settings`, settings file, `--effort ultracode` (→ xhigh), `/effort ultracode`, SDK `apply_flag_settings` | **confirmed** | v1 enter full + skill (lines 9–10); v13 project `.claude/settings.json` `{"ultracode":true}` → enter full + skill; v3 `--effort ultracode` → enter + `{"effort":"xhigh"}`; v4 `--effort low --settings '{"ultracode":true}'` → enter + `{"effort":"low"}`; `claude-aws --help` lists only `(low, medium, high, xhigh, max)`; interactive `/effort ultracode` printed `Ultracode on (this session only): dynamic workflows on every task. Effort stays medium.`; v10 `apply_flag_settings {ultracode:false}` → `success`, T2 `ultra_effort_exit` |
| 4 | "Separate from effort; `/effort high` does not turn ultracode off" | **corrected** (holds interactively, wrong for the SDK) | Interactive: `/effort high` → confirm dialog → status `● high · ultracode · /effort` → `/effort ultracode off` printed `Ultracode off. Effort stays high.` SDK: v17 `{ultracode:true}` → `{effortLevel:"ultracode"}` (effort xhigh, ultracode true) → `{effortLevel:"high"}` → `get_settings` `ultracode:false, ultracodeRequested:false`. v19/v20 `--settings '{"ultracode":true}'` then `{effortLevel:"high"\|"low"}` → `ultracode:false` while the flag layer still read `{'ultracode': True, 'effortLevel': 'high'}`. v21: T1 line 8 enter full, effort medium; after `{effortLevel:"high"}`, T2 line 29 `{"type":"ultra_effort_exit"}`, effort `high`. Source `Idi` @63162035 `let I=s??(M\|\|(ONr(n.model,C,r)?!1:void 0))`; Remote Control `Ggr` @42253616 `else if(u&&i.ultracode)i={...i,ultracode:!1}` |
| 5 | Not persisted; resume without the flag → exit | **confirmed** | `claude-aws -p "$P" --resume <v3 id>` → v3 transcript line 30 `{"type":"ultra_effort_exit"}`, effort back to `medium`; `--resume <v1 id> --settings '{"ultracode":true}'` → no new reminder |
| 6 | Sparse cadence at the default N=10 (was **[inferred]**) | **confirmed, upgraded to verified-experiment** | v9 `drive.py` 13 turns with `--settings '{"ultracode":true}'`: line 8 turn 1 `reminderType:"full"`; line 83 turn 12 `{"type":"ultra_effort_enter","reminderType":"sparse"}` → `Ultracode is still on — use the Workflow tool; see the Ultracode section of the workflow authoring reference.`; nothing on turns 2–11 or 13. "Every 11 turns afterwards" remains inferred |
| 7 | `las()` override order (env → GrowthBook → 10) | **corrected** (omission) | @35726348: `let e=i.CLAUDE_CODE_JUNIPER_SUNDIAL;…let n=L5n(Rc()?.tengu_juniper_sundial);…let r=L5n(S("tengu_juniper_sundial",null));…return aas.TURNS_BETWEEN_MAINTENANCE`. There is an extra `Rc()` source |
| 8 | Model gating: sonnet-4-6 inert, Workflow tool still present; `--effort ultracode` clamps to high | **confirmed**, offset fixed | v6 `--model global.anthropic.claude-sonnet-4-6 --settings '{"ultracode":true}'` → no enter, no skill, Workflow present (sha `78a113f0d17e1f4b`), effort `high`. v22 `--model global.anthropic.claude-sonnet-4-6 --effort ultracode` → 12 tools including Workflow, `grep -c '"ultra_effort_enter"'` → `0`, `output_config {"effort": "high"}`. Bedrock then failed with "not available on your bedrock deployment", which is incidental. `T$`/`qg` are at @26520944, not @26520303 |
| 9 | Workflow gating (`enableWorkflows:false`) | **confirmed** | v7 `--settings '{"ultracode":true,"enableWorkflows":false}'` → 11 tools, no `Workflow`, no enter. `bBs` @26497943 reasons: `unsupported_runtime`, `managed_settings` (incl. `CLAUDE_CODE_DISABLE_WORKFLOWS`), `org_policy`, `unavailable`, then `enableWorkflows` |
| 10 | `get_settings` availability fields | **added** (omission) | v10 `get_settings` → `ultracode:true, ultracodeRequested:true, ultracodeAvailable:true, ultrathinkAvailable:false`; v11 (sonnet-4-6) and v12 (`enableWorkflows:false`) → `ultracode:false, ultracodeRequested:true, ultracodeAvailable:false`; v18 sonnet `apply_flag_settings {ultracode:true}` → `success` but still unavailable. Handler @64148317 |
| 11 | Keyword: human-typed only, quote/path-aware, disable setting, `alt+w` | **confirmed** | v5 `-p "ultracode harness test: …"` → no `workflow_keyword_request`. Interactive: hint `Dynamic workflow requested for this turn · alt+w to ignore`, then attachment + skill. Typing ``Second test: what is `ultracode`, "ultracode", (ultracode)? See ultracode.js, /ultracode, x-ultracode, and is it ultracode? …`` attached nothing. `alt+w` → `Ultracode keyword ignored for this prompt · alt+w to undo`, nothing attached. Re-run with `--settings '{"workflowKeywordTriggerEnabled":false}'`, typing `ultracode disabled-trigger test: …`: no hint on screen, and `grep -c -E '"workflow_keyword_request"\|"ultra_effort_enter"'` on the transcript → `0`. Producer @35734403 has `k?.isHumanTypedPrompt&&!k.suppressWorkflowKeyword&&Ozn()`; schema text is present (`grep -c -F` → 2) |
| 12 | Skill auto-load, dedup, and verbatim pedagogy quotes (§2.4, §2.3 Workflow description) | **confirmed** | v1 lines 9–10: `<command-message>workflow-authoring</command-message>…<skill-format>true</skill-format>` plus the 16,995-char reference. `cmp` against `/tmp/cxu-scratch-ultracode/authoring-ref.txt` → identical. Every §2.4 quote is a substring of the live text (script: `mismatches 0`), and every §2.3 Workflow description quote is in `v1.wfdesc.txt`. v10 T4 (re-enable) and interactive Turn A (keyword earlier): no second load. Source @58512644 `NQt(...)!==null` → `[]` |
| 13 | Main-thread-only injection | **added** (omission) | v14 (ultracode on, model told to call `Agent` once): main transcript `grep -c '"ultra_effort_enter"'` → `1`; `subagents/agent-acdf80e7729da41e6.jsonl` `grep -c -E 'Ultracode\|ultra_effort\|Workflow authoring reference'` → `0`, tools `['Agent','Bash','Edit','Read','Skill','ToolSearch','DeferredToolPlaceholder','Write']`, no `Workflow`. Source: producers in `wn=Ne?[…]` with `Ne=!n.agentId` |
| 14 | Concurrency-cap bypass (was source-only) | **confirmed, upgraded to verified-experiment** | v15 `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=1 … --allowedTools "Agent Bash"`, two parallel `Agent` calls running `sleep 20`, no ultracode → `Concurrent subagent limit reached. You can run 1 subagents at once. Do not retry. …`. v16, same with `--settings '{"ultracode":true}'` → both `Async agent launched successfully`. `hr` @41243108 also bypasses on `tengu_amber_kestrel`; default cap `sOs=20` |
| 15 | Anti-injection: `ANt` "applied to generated labels and served text, so they render as `ultra-code`" | **corrected** | Validator text @17668094/@41464201 is a *rejection* reason. `ANt` uses: comparison inside the validator; widget-id sanitizer `yHi(e){return Z(ANt(e.replace(/[^\w.-]/g,"")),64)}`; served resume text `ANt(t)!==t` → `usage_limit_served_text_rejected` (rejected, not rewritten) |
| 16 | ultrathink "also calls `setTurnEffort("xhigh")`" | **corrected** (now [verified-source], not observed live) | v8 `-p "ultrathink harness test: …"` → line 5 `{"type":"ultrathink_effort"}` (fires in `-p`, so it is not human-gated), system text `The user included the keyword "ultrathink", requesting deeper reasoning…`, but `output_config {"effort":"medium"}`. Typed interactively at effort high: attachment present, effort stayed `high`. The boost is a separate function `Uu`, gated by `Wl(T.origin)&&!T.textNotTyped&&…&&NNr(…)`, and `get_settings` reported `ultrathinkAvailable:false` |
| 17 | ultrareview keyword "runs a cloud multi-agent review" | **corrected** | `rks` is referenced only in `Bl=k1()?rks(la):[]` (prompt-input hint "Run /code-review ultra after Claude finishes to review these changes in the cloud"). `claude-aws ultrareview --help` → `Usage: claude ultrareview [target] [options]`, with `--json`, `--no-post`, `--post`, `--timeout <minutes>` (default 45), `--trust-workspace` |
| 18 | Behaviour change (exp19 vs exp20) | **confirmed from artifacts** (not re-run; n=1 per arm) | `/tmp/cxu-scratch-ultracode/exp19/out.json`: `num_turns 2`, 1 denial (`Workflow`, script 12,236 chars, `meta.phases` Research "5 angle-specific researchers extract claims" / Verify "2 lens-diverse skeptics per angle try to refute each claim" / Synthesize / Critique). `exp20/out.json`: `num_turns 1`, 0 denials, starts `# Token bucket vs. leaky bucket for an HTTP API gateway` |
| 19 | Workflow-description variant on models without system turns (`lia`) | **confirmed live** (was source-only) | v6 Workflow desc sha `78a113f0d17e1f4b` ≠ `2d6f1471a1e6603e`; the diff is `(you'll see a system-reminder confirming it)` / `(a system-reminder confirms it)` vs "a message from the system". Other meta context arrived as `<system-reminder>` text in user messages |
| 20 | Codex hook file:line references in §4 | **confirmed**, wording tightened | `/tmp/cxu-src/codex` (read-only): `user_prompt_submit.rs:119-178` builds `additional_contexts`; `discovery.rs:686-692` applies `additional_context_limit` to PreToolUse, PostToolUse, SessionStart, UserPromptSubmit, SubagentStart; `app-server-protocol/src/protocol/v2/hook.rs:20` lists `PreCompact, PostCompact` |

**Unverifiable in this pass:**
- Remote Control `apply_flag_settings`: there is no claude.ai Remote Control on Bedrock, so this is source-only.
- Re-injection after auto-compaction: not tested.
- The real GrowthBook / `Rc()` values of `tengu_juniper_sundial`, `tengu_amber_kestrel` and `tengu_workflows_enabled`, and what `Rc()` is.
- The ultrathink xhigh boost, which was never triggered on this setup.
- The interactive `/effort ultracode` error on a non-xhigh model.
- Whether the sparse reminder recurs every 11 turns after turn 12.
- The "Large workflow" footer suppression: source only, never triggered live.

**Net:** the core claims hold. These are the mode's switches, gating, reminder texts and cadence, the
byte-identical system prompt and tool description, the skill auto-load and dedup, the keyword rules,
non-persistence, and the verbatim pedagogy. The corrections are at the edges: the SDK/RC
effort-change interaction, ultrathink, ultrareview, `ANt`, one offset, and three omissions
(main-thread scope, `get_settings` fields, the `Rc()` override).
