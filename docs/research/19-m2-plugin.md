# 19 - M2: plugin, hooks, installer and live checks

Implementation round, 2026-11-14. This covers milestone M2 of `docs/PLAN.md`, except its real-model checks (steer, compaction, over-trigger), which need a live Bedrock login and are owed (see the end).

## What was built

| File | Purpose |
|---|---|
| `marketplace/plugins/codex-ultra/hooks/cxu_hook.py` | One stdlib script for SessionStart, UserPromptSubmit, SubagentStart, PreToolUse and Stop (PLAN §3.2). It handles toggles and the keyword, FULL/SPARSE/EXIT/KEYWORD/CHILD, lever B and the root spawn rule, `ultra status/resume/cancel`, and the Stop guard (ADR 0012, amended). |
| `marketplace/plugins/codex-ultra/text/*.md` | The mode texts. FULL carries the loader line for the installed runtime. |
| `marketplace/.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`, `hooks/hooks.json` | The local marketplace `codex-ultra-local` and the plugin `codex-ultra`. |
| `tools/cxu_admin.py`, `tools/plughash.py` | `install`, `trust`, `doctor` and `uninstall` (PLAN §7, ADR 0020). |
| `runtime/cxu.js` | Adds the run owner token (ADR 0018) and `progress.json` for `ultra status`, written at most every 2 s. Unit tests: 31, up from 29. |
| `test/contract/test_{hook,admin}.py` | 36 contract tests for the hook and the installer. |
| `test/live/m2_live.py` | Live checks in real Codex sessions on a mock model. |
| `experiments/m2-plugin/`, `experiments/m2-live/` | The probes behind findings 5, 6 and 8-11, and the `m2_live` results. |

Usage:
- `python3 -m pytest test/contract`.
- `node --test 'test/unit/*.test.mjs'`.
- `python3 -I test/live/m2_live.py --bin PATH [--bin PATH ...] [--only CASE] [--out FILE]` exits 0 only if every check passes.

**Method.**
- As in report 18, the mock plays the root and the children (ADR 0017), so these checks test mechanics, not model behaviour.
- Each binary gets a scratch home under `/tmp/cxu-scratch-m2/`, set up the way a user would set one up:
  - `cxu_admin install --apply`;
  - the real `codex plugin marketplace add` and `codex plugin add`;
  - `cxu_admin trust --apply`;
  - `cxu_admin doctor`.
- `XDG_DATA_HOME` points into the scratch dir. Workflow cells load the runtime from there with FULL's own loader line. The real `~/.local/share/codex-ultra` was asserted absent, so a fallback to it would have failed.
- A home `hooks.json` with a matcher-less PostToolUse hook stands in for agentmemory and logs every call.
- **The mock follows the hook texts literally.**
  - It runs the cell the `ultra cancel` context hands it.
  - On `ultra resume` it re-runs the workflow with the runId.
  - It makes an orphaned cell the way a model would: it acks a plain steer without calling `wait` again.
- No daemon socket was opened, and nothing under `~/.codex` was written.

## Results

Binaries as in report 17: 0.167.1 (`~/.local/bin/codex`), and 0.167.2 and 0.168.0 (the app-server-daemon releases). The run is in `experiments/m2-live/results.json`.

All 24 checks passed on all three binaries (one full run each).

| Check | What passed |
|---|---|
| `setup` | `install --apply`, `marketplace add`, `plugin add`, `trust --apply` and `doctor` all exit 0 |
| `mode.on`, `mode.resume`, `mode.off` | A blocked `ultra on` puts FULL into the next request, once. That still holds after an app-server restart and `thread/resume`. `ultra off` adds EXIT. |
| `mode.keyword` | With the mode off, a keyword prompt gets KEYWORD and FULL. The plain prompt after it gets EXIT. |
| `mode.default`, `mode.sparse` | After `ultra default on`, a new thread gets FULL at SessionStart. The 10th prompt after FULL gets no SPARSE; the 11th gets one. |
| `spawn.root_rule`, `spawn.adhoc_off` | With the mode on, an ad-hoc `spawn_agent` in a cell rejects with the root-rule reason and 0 child requests. With the mode off it resolves, and the child gets no CHILD. |
| `child.text`, `leverB` | Each of 3 runtime children gets CHILD once and FULL never. A child's own spawn rejects with the lever B reason, with 0 grandchild requests. |
| `steer.status` | `ultra status` sent as a steer mid-run: the model sees the run's phase and counts as context and resumes `wait`. The run completes. |
| `post.count` | The home PostToolUse stand-in logged 64-66 calls for a 3-agent, 6 s run (finding 8). |
| `stop.guard`, `stop.once` | Ending the turn while the run is `running` gets one Stop block. A model that waits gets the run to `completed`. A model that ignores the block ends the turn after that one block, and the run stays `running`. |
| `status.midrun`, `resume.adopt`, `owner.guard` | `ultra status` reports the orphaned run. `ultra resume` completes the same runId: 3 adopted, 3 spawns in total. The old cell then returns `superseded`. |
| `cancel.cell`, `cancel.children`, `cancel.orphan` | `ultra cancel` returns `interrupted: 3` and marks the thread file and `result.json` `cancelled`. None of the 3 children reaches its end stamp, and the old cell returns `superseded`. |
| `toggle.zero`, `toggle.banner` | Over 12 toggles: 0 model requests, 0 token-usage notes, every turn `completed`. Each banner arrived via `hook/completed`. |
| `noapproval` | 0 approval escalations across the run. |

## Findings

1. **Toggles cost nothing; a blocked `ultra on` still delivers FULL** [verified-experiment, `m2_live`, three binaries].
   - Toggle prompts went through UPS `decision: block` with the banner as the reason. Across the toggle turns there were 0 model requests and 0 `thread/tokenUsage/updated` notifications. The turn still ends `completed`.
   - The client gets the banner only in the `hook/completed` notification.
   - The `additionalContext` of the blocked `ultra on` (FULL) reached the model on the next turn. That held after an app-server restart and `thread/resume` as well, with no second copy.
2. **How hook text reaches the model** [verified-experiment, request logs].
   - SessionStart and UPS `additionalContext` arrive as `developer` messages, verbatim.
   - A Stop block reason arrives as a `user` message `<hook_prompt hook_run_id="stop:…">…</hook_prompt>`, XML-escaped, and stays in the history. The first Stop text had `"<its cell id>"` in it, which the model saw as `&lt;its cell id&gt;`. The reason now holds no `<`, `>` or `&` (contract test).
3. **A PreToolUse deny on a nested call rejects its promise** [verified-experiment, `m2_live`].
   - `tools.collaboration__spawn_agent(...)` in a cell rejects with `Tool call blocked by PreToolUse hook: <reason>. Tool: collaborationspawn_agent`.
   - The mode-on root rule and lever B both reached their cells this way. No child or grandchild request followed.
4. **CHILD reaches runtime children only** [verified-experiment, `m2_live`].
   - At SubagentStart the child's rollout already exists. Its first line carries the `agent_path` the hook checks against `names/<task>`.
   - All 3 runtime children got CHILD exactly once and FULL never. An ad-hoc child (mode off) got neither.
5. **A blocked steer ends the turn and orphans the cell** [verified-experiment, `probe_m2`, three binaries]. With the steer `ultra status` blocked, the root turn ended `completed`, the steer text reached no request, and the cell stayed yielded. ADR 0019 follows from this: a steer is never blocked, and a toggle sent as a steer is answered by context instead.
6. **An orphaned cell's calls run only while a later turn is active** [verified-experiment, `probe_stall`, five variants × three binaries].
   - The probe cell called `exec_command` once a second; the root turn ended after 2.5 s. From then on, each later turn let exactly one stalled call through as it began: calls made at 3.3 s, 13.0 s and 25.0 s ran at 12.0 s, 24.0 s and 36.0 s, when turns T2-T4 started.
   - Variants:
     - `wait` with a 5 s yield from a later turn let the calls run once a second during the wait, and returned `Script running with cell ID 1`.
     - `wait {terminate: true}` returned `Script terminated`, and no call ran after it.
     - `turn/interrupt` killed the cell outright.
   - This is why an orphaned run needs `ultra resume` (or the Stop guard) to make progress. It is also why the owner token exists: when the old cell's stalled calls run during the resume turn, the token check stops them.
7. **Orphan, resume, cancel and the owner token** [verified-experiment, `m2_live`].
   - With the model ignoring the Stop block, the turn ended after one block and the run stayed `running`.
   - `ultra status` then showed the run's phase and counts at 0 requests.
   - `ultra resume` adopted all 3 children: 3 `started`, 3 `adopted`, 3 results, 3 spawns in total.
   - `wait` on the old cell then returned its brief with `"status":"superseded"`.
   - `ultra cancel` interrupted all 3 children, and none reached its end stamp. It marked the thread file and `result.json` `cancelled`, the old cell went `superseded`, and the cancel turn had no Stop block.
8. **PostToolUse fires on every nested call, the runtime's own included; the poll sets the rate** [verified-experiment, `m2_live`, `probe_post_rate`, three binaries].
   - The matcher-less stand-in fired for `collaborationlist_agents` polls, for `collaborationspawn_agent`, and for the runtime's own `exec_command` calls (tool name `Bash`), in root cells and in children alike. A 3-agent, 6 s run logged 64-66 calls.
   - With one child sleeping 150 s, the root calls by time since the child started were:

     | Window | 0.167.1 | 0.167.2 | 0.168.0 | Poll interval (`cxu.js` `interval`) |
     |---|---|---|---|---|
     | 0-10 s | 21 (126/min) | 21 (126/min) | 20 (120/min) | 500 ms |
     | 10-60 s | 24 (29/min) | 24 (29/min) | 25 (30/min) | 2 s |
     | 60-150 s | 18 (12/min) | 18 (12/min) | 18 (12/min) | 5 s |

   - The bands are measured from the last spawn, so a run that spawns in waves goes back to about 120 a minute for 10 s after each wave. PLAN's "about 12 per minute" holds only after the first minute.
   - The stand-in costs one process start per call. agentmemory's own per-call time was not measured; it would be paid on each of these calls, since its hook is sync.
9. **The installer and Codex's own config writes** [verified-experiment, `probe_toml_layout`, `probe_admin`, three binaries].
   - With the block appended at EOF and no `[features]` table of the user's, Codex wrote between our markers (3/3): `[marketplaces]` and `[plugins]` from the plugin commands, and `[hooks.state]` with all 5 rows from the TUI's trust write. With a user `[features]` table, or with the block before the first table, nothing landed inside it (9/9). ADR 0020 records this.
   - Offline trust hashes equal `hooks/list` `currentHash` for all 5 hooks, and the hooks list as `trusted` from a fresh app-server.
   - Install, plugin add, trust (offline or the TUI's `config/batchWrite`), two more Codex writes, doctor, plugin remove and uninstall gave back the original config plus exactly Codex's own two writes, with no `codex-ultra` line left (6/6).
10. **Coexistence with agentmemory** [verified-experiment, `probe_m2`]. A plugin hook and a home `hooks.json` hook both injected at SessionStart and at UPS; neither was suppressed. A 3,000-character SessionStart context arrived whole. The approval reviewer session got none of either's context and fired no hook events.
11. **Hook payloads** [verified-experiment, `probe_m2`].
    - Every event carries the root `session_id`; child events add `agent_id`.
    - SessionStart fires only for the root.
    - SubagentStart's `transcript_path` is the child's rollout.
    - Hook processes see `PLUGIN_ROOT`, `PLUGIN_DATA` (`<home>/plugins/data/<plugin>-<marketplace>`), `CODEX_HOME` and the app-server's `XDG_DATA_HOME`. Cell shells see `XDG_DATA_HOME` too: the loader found the scratch runtime.

## Choices made in this round (not dictated by the plan)

- **Plugin location.** The plugin lives in `marketplace/plugins/codex-ultra/`, the path `codex plugin marketplace add` expects.
- **Runtime location.** The runtime goes under `${XDG_DATA_HOME:-~/.local/share}`.
- **Stop guard.** It fires only while the run is `running`, once per runId and thread-file mtime (ADR 0012 amendment).
- **CHILD.** It goes only to children whose rollout names a runtime task record.
- **Toggles sent as a steer.** `ultra on/off` as a steer changes the mode at once, but defers FULL or EXIT to the next turn.
- **No hook log.** The hook keeps none.
- **Lever B.** It denies child spawns even with the mode off.
- **Deferred.**
  - `lastUserPromptAt` moves to M8 (ADR 0013).
  - The version line moves to `doctor`.
  - `agents/<id>` and SubagentStop move to M4.

## Not covered here (owed elsewhere)

- **Real-model checks for M2.** They need `aws.bin sso login --profile consegna`:
  - steer ≥4/5;
  - compaction n≥3;
  - over-trigger ≤10% and substantive ≥95% with the edited FULL.
- **Whether a real model obeys the Stop reason and the resume/cancel contexts.** Here the mock follows them literally. This belongs to the real-model checks and M6.
- **The TUI.** The hooks dialog `t` was replaced by its `config/batchWrite` equivalent, and banners were read from `hook/completed`, not from the screen. M6 and M7 cover the TUI.
