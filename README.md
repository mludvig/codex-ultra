# codex-ultra

An _ultra_ mode for the [Codex CLI](https://github.com/openai/codex).

For a substantive task (a review, audit, bug hunt, design or research question) Codex writes a multi-threaded parallel _workflow script_ instead of handling the whole task in one context.

The workflow then:

1. hands the work to sub-agents;
2. often has more agents try to refute what they found;
3. merges the results.

It is modelled on Claude Code's _dynamic workflows_ and its _ultracode_ mode.

## Why

![Without: one agent does everything. With ultra on: Codex writes a workflow script; sub-agents review in parallel, others try to refute their findings, and the results are merged.](docs/img/with-without.svg)

| | Codex alone | Codex with _ultra on_ |
|---|---|---|
| Parallel work | One agent; sub-agents only if you ask for them | Up to 8 sub-agents at a time, each starting with a fresh context |
| Who checks a finding | The agent that made it | Another agent asked to disprove it, if Codex's script includes that step (nothing enforces this yet) |
| After Esc or a restart | You ask again | `ultra resume` re-runs the workflow. Finished agents come from its journal, and the others are picked up where they are (tested with a mock model) |
| Cost | Baseline | Not measured for this release. Early prototypes took 2-3x the time and 6-10x the tokens |

Codex decides when to start a workflow, guided by the ultracode mode's instructions.

## Use

Type these as a prompt in a Codex session:

| Prompt | Effect |
|---|---|
| `ultra on` / `ultra off` | Turn the mode on or off for this session |
| `ultra default on` / `ultra default off` | Set whether new sessions start with it on (default: off) |
| `ultra status` | Show the mode, the default, and this session's latest run. While a run is going, it adds the phase and agent counts. |
| `ultracode` in a prompt | Use the mode for just that prompt |
| `ultra resume` / `ultra cancel` | Continue or stop this session's unfinished run (tested with a mock model) |

Each `codex exec` call is a new session. There, use `ultra default on` or the `ultracode` keyword.

**How these are answered:**
- A hook applies `on`, `off`, `default` and `status` and hands the model a one-line banner. The model repeats it in one sentence and does nothing else, at the cost of one model request (ADR 0021). On the real model this held for 12 of 12 toggles.
- The same commands sent while a workflow runs work the same way, and the model then goes back to waiting on the run.
- `resume` and `cancel` give the model an instruction when the session has an unfinished run.

**While a workflow runs:**
- **Steer:** send a message. Codex acknowledges it, keeps waiting, and works it into the final answer. This held 5/5 through the app-server; typing a steer in the TUI is untested.
- **Esc:** ends the turn, but the sub-agents keep running. `ultra resume` picks the run up again.
- **Long runs:** after 29 minutes the cell returns `incomplete` and Codex tells you; the sub-agents keep running. Reply "continue" or `ultra resume`.

**Output:** Codex writes the answer itself. Each run also saves `report.md`, `result.json` and `journal.jsonl` in its own folder, `/tmp/codex-ultra-$UID/<project>_<hash>/<runId>/`. Finished runs are deleted after 7 days. To find the newest:

```sh
ls -dt /tmp/codex-ultra-$(id -u)/*/wf_*/ | head -1
```

**Edits:** a workflow can change files, because sub-agents run under your normal sandbox and approval settings. Codex is told to give each agent its own files and to finish with a test run. If your instructions ask for a plan check, Codex confirms the plan with you before the workflow starts, and writes the implement agents' tasks itself. Sub-agents don't ask you. One that can do none of its step answers `BLOCKED:`, and the run is then `degraded` (ADR 0022). Sub-agents can't write `.git`, so Codex makes any commits itself. For a runtime-enforced plan → critique → implement → review loop, use refine (below).

**Refine:** `$codex-ultra:refine <task>` runs a fixed loop for a task that deserves it (ADR 0025). It works with the mode on or off, and only when you name it.
1. Codex names the lenses it will use and starts. The defaults are security, usability, operations, architecture, documentation and tests. Add or drop lenses in your message, e.g. `lenses: +webdesign -documentation`, up to 8.
2. A planner writes the plan, one critic per lens attacks it, and a reviser takes or rejects each finding.
3. Workers implement the plan. Every lens then reviews the diff, for at most 3 rounds, with fixes after rounds 1 and 2.
4. The run stops only for a choice that is yours: an open design preference, a must-fix the reviser rejected, or a finding that needs your call. It asks numbered questions with a default, and your next message answers them ("Q1 b, rest default"); `ultra cancel` drops the run.
5. The report starts with any questions, then a table of findings per lens and round, what is still open, paths to check first, the decisions, what the critique changed, what was overruled or left as is, and the test run. It is saved as `refine.txt` in the run folder, never in your project. Nothing is committed.

```
lens           plan f/a/r  R1 n/c/o   R2 n/c/o   R3 n/c/o
security       2/2/0       1/2/1      0/1/0      -
usability      1/1/0       0/1/0      0/0/0      -
(f found, a adopted, r rejected; n new, c closed, o open after the round; -- critic gave no result; - not run)
```

## Install

You need:
- codex-cli 0.170.0 or older; it was tested from 0.167.1. Newer versions get an `untested` warning, and Codex's code mode is still under development.
- Python 3.11 or later, or [uv](https://docs.astral.sh/uv/). `./codex-ultra` uses the first `python3`, `python3.14` … `python3.11` that is 3.11 or later, and otherwise runs through `uv`.
- A writable sandbox in the folders where you use it. Codex runs a folder it has no trust entry for read-only, and workflows then stop with a hint; `ultra on` warns about it too. Mark the folder trusted, either at Codex's trust prompt or with `trust_level = "trusted"` under `[projects."<path>"]` in `config.toml`, or choose a writable mode with `/permissions`. Don't use `untrusted`: Codex then asks you before every command.

**Try it on a copy of your Codex home first:**

```sh
export CODEX_HOME=/tmp/cxu-try/codex XDG_DATA_HOME=/tmp/cxu-try/share
mkdir -p "$CODEX_HOME" && cp ~/.codex/config.toml "$CODEX_HOME"/   # plus auth.json, if you have one
```

- Run everything from this shell, `codex` included. The tests also removed the `[mcp_servers]` and `[hooks]` tables from the copy.
- To install into `~/.codex` itself, open a new shell without these two variables and run the same steps.

**Steps.** Run this from a checkout of this repo, to install and again after each `git pull`:

```sh
./codex-ultra install --dry-run   # optional: show what would change
./codex-ultra install
```

Each step checks first and acts only when it is out of date; when all is current, `install` changes nothing. The steps:
1. copy the runtime;
2. add the marketplace (or re-point it at this checkout);
3. `codex plugin add`, when the cached plugin differs from the repo;
4. add the block to `config.toml`;
5. trust the plugin's hooks, which a changed hook file needs again.

Before the first write, it backs up `config.toml` to `config.toml.cxu-bak-<time>`. It then runs `doctor`. If anything changed, it also runs one live `codex exec 'ultra status'`, which costs one model request (`--no-verify` skips it), and checks that the hook's banner reached the model. Restart open Codex sessions after a change. `./codex-ultra doctor` repeats the read-only check, and `--codex BIN` picks a codex binary other than the one on `PATH`.

**What `install` changes.** These changes apply to every session in that Codex home, even with the mode off:
- It copies the runtime to `${XDG_DATA_HOME:-~/.local/share}/codex-ultra/`.
- It adds a marked block to `config.toml`, before the first table, that turns on:
  - code mode, with a 30-minute exec yield, so any code cell may wait up to 30 minutes (Esc or a message interrupts it);
  - multi-agent V2, with up to 9 threads (the root plus 8), and two short sub-agent instructions that every session sees.
- The plugin's hooks stop sub-agents from starting their own, whether the mode is on or off.
- If `config.toml` already has `[features.code_mode]` or `[features.multi_agent_v2]`, `install` stops and prints the keys to merge by hand.
- Codex then shows two warnings with this route:
  - each session starts with "Under-development features enabled: code_mode";
  - each turn warns that the model "does not advertise Code Mode support".

**Optional:** if you use the app-server daemon, add `"shutdown_grace_seconds": 300` to `~/.codex/app-server-daemon/settings.json`. 300 is the maximum; the default is 60.
- On a daemon update, a running workflow then gets up to 5 minutes to finish instead of 1.
- Longer runs still lose their in-flight agents and need `ultra resume`.
- This was tested with an emulated update only.

**Uninstall.** Run it in a shell with the same variables you installed with:

```sh
./codex-ultra uninstall   # --dry-run shows what it would do
```

It does the following:
- removes the block and the trust rows from `config.toml` (with a backup), then the plugin and the marketplace;
- deletes the plugin's mode state, the runtime, and this home's thread registry under `/tmp/codex-ultra-$UID/`.

Run dirs under `/tmp/codex-ultra-$UID/` are shared by every Codex home, so they stay; finished runs are deleted after 7 days.

## Claude Code heritage

Two Claude Code features, rebuilt from what Codex already has:

| Claude Code | codex-ultra |
|---|---|
| **Workflow tool:** a JS script that runs sub-agents with `agent`, `parallel` and `pipeline` | A similar API in `runtime/cxu.js`, run as one Codex code-mode cell. The sub-agents are Codex's own multi-agent threads. Claude Code scripts don't run unmodified: there is no `meta`, `budget`, `workflow()` or worktree support. |
| Every agent call is journaled, so a run resumes by `runId` | The same cache keys as Claude Code. A resumed run reuses finished calls and reattaches to agents still running. |
| **ultracode:** a standing mode that tells the model to orchestrate | A Codex plugin whose hooks add the mode text on `ultra on`, a short reminder on every 11th prompt (Claude Code's cadence), and an exit note on `ultra off`. |
| The `ultracode` keyword opts one prompt in | The same keyword, matched the same way: not inside quotes, brackets or paths. |
| Sub-agents get no mode text and no Workflow tool | Sub-agents get a short note instead, and a hook stops them from starting sub-agents of their own. |

The main difference is how a workflow runs. Claude Code runs it in the background and notifies you when it ends. Here it runs in one blocking code cell inside your Codex turn, for up to 29 minutes, under your sandbox and approval settings. You can still type to steer it.

## Author

~Michael Ludvig~ Claude Code with Opus 5.5 in ultracode mode
