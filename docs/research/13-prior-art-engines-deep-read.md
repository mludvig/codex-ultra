# 13 - Prior-art engines, deep read: fork, vendor or learn-only

Round 2, 2026-11-13. Two binaries were used:
- `B1`: Codex CLI 0.167.1 (`codex` on PATH, resolving to `~/.codex/packages/standalone/releases/0.167.1-x86_64-unknown-linux-musl/bin/codex`);
- `B2`: the managed 0.167.2 binary at `~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`, run only against the scratch home.

The model was `global.openai.gpt-6.1-sol` on Bedrock at `model_reasoning_effort="low"`. Codex source was read from `/tmp/cxu-src/codex/codex-rs` (rust-v0.167.1), read-only.

The five repos reviewed are read-only clones under `/tmp/cxu-scratch-priorart/repos/<owner>_<name>`, called `$R` below. Third-party code was only read, never executed. The exception is two offline test suites, which ran inside a bwrap jail with no network, a fake `$HOME` and a stub `codex` (E10).

All homes, repos, traces and the prototype are under `/tmp/cxu-scratch-prior-art-deepread/`, called `$P` below. The scratch `CODEX_HOME` (`$P/home`) is a copy of `~/.codex/config.toml` with these changes:
- `[mcp_servers.*]` and `[hooks.*]` removed;
- `features.memories=false`;
- the scratch repo `$P/repo` trusted.

It keeps the user's `approvals_reviewer = "auto_review"`, which turns out to matter (E8). No hooks were used, no daemon was started, and nothing connected to `/tmp/codex-daemon-$(id -u)/`.

Tags: `[verified-experiment]`, `[verified-source]`, `[inferred]`. `n` is the number of independent runs.

An adversarial verification pass re-tested the load-bearing claims live and is appended at the end. Text it changed is marked **(verification Vn)** or **(verification, source)**, pointing at the matching V or S row there.

---

## 1. TL;DR

1. **Verdict: fork none of them.**
   - **ultracodex:** vendor a few modules (Apache-2.0, so keep the NOTICE). It is the most CC-faithful engine.
   - **pi-dynamic-workflows:** learn from it for journal, resume and delivery design. It has the only correct CC-style prefix resume.
   - **scasella, just-every and ODW:** learn-only.
   - **Why no fork:** every one of them has at least one load-bearing defect against 0.167.x, or a hosting model that does not fit codex-ultra. [verified-source + verified-experiment, per row below]

   | Engine | Verdict | Main reason |
   |---|---|---|
   | YuanpingSong/ultracodex | **Vendor selected modules** | Closest to the CC contract: pure-literal meta, null-on-failure `agent()`, barrier `parallel()`, variadic `pipeline()`, 1000/4096 caps, one-level shared `workflow()`, output-token budget that throws. Defects: no replay resume; a `denied` reply that is not valid in the protocol (dead code on 0.167.x, which never sends legacy approvals, verification V11); bare model id invalid on Bedrock; macOS-only nested-sandbox fix; one app-server process per agent. Also scoped far wider than needed (multi-backend, org, cron, TUI). |
   | QuintinShaw/pi-dynamic-workflows | **Learn (design)** | The only engine with CC's longest-unchanged-prefix resume (positional call index, plus a `replay-completed` mode), shared runtime across nesting, determinism guards, and follow-up delivery with keyword arming. It is bound to the Pi harness. |
   | scasella/claude-dynamic-workflows-codex | **Learn-only** (MIT snippets allowed) | Hosted in Claude Code. Its fallback handler auto-accepts any approval request. That is latent: its threads start with `approvalPolicy:"never"`, so no request arrived in 7 live runs (verification V12). It also evaluates `meta` with `new Function` in the host realm, uses a content-addressed (not prefix) journal, budgets total tokens by default, and does not share the agent cap or depth limit across nested `workflow()`. |
   | just-every/plugin-ultracode | **Learn-only** (no LICENSE file) | Its plugin, skill and goal UX is the right shape. But it runs scripts as a host-realm `AsyncFunction` behind a regex deny-list, budgets total tokens and returns null instead of throwing, replies with an invalid `denied`, ships an invalid default model and stale comments, and does no nested-sandbox handling. |
   | Suraj1235/open-dynamic-workflows | **Learn-only** | Its QuickJS isolation and async run/status/result MCP shape are useful patterns. But its API is not CC's, and its workers are raw LLM API calls rather than Codex agents. Its 600 s blocking wait exceeds Codex's 300 s MCP default, and it writes `~/.codex/config.toml` while ignoring `CODEX_HOME`. |

2. **New load-bearing Codex finding: an engine launched from a Codex shell on Linux cannot sandbox its workers.**
   - **Mechanism:**
     - The outer bwrap masks the shared daemon socket directory with `--perms 000` (bwrap.rs:414-420, 816-847).
     - Any inner `read-only` or `workspace-write` command then fails with `error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700` (uds daemon_directory.rs:28-36, linux_run_main.rs:461-464).
     - Every *non-escalated* inner command fails: 4/4 E8 runs and 6/6 E7c runs. The verification pass saw the same in 25/25 runs on both binaries, covering exec-in-exec, exec-in-`codex sandbox`, a TUI outer and app-server-hosted workers (V1). [verified-experiment, both binaries]
   - **What happens next depends on the approval config:**
     - With the user's `approvals_reviewer = "auto_review"`, the model re-runs the command with escalation and the auto-reviewer approves it unsandboxed. A "read-only" worker then wrote into the repo: 1/4 runs with a neutral prompt, 4/4 when told to retry with escalation. [verified-experiment]
     - **(verification V3) This escape is not caused by nesting.**
       - Under the same config, a *non-nested* `codex exec --sandbox read-only` given a plain write task escalates up front, and auto_review approves it. Files were written 4/4, and `rm -rf .git data.txt` ran 2/2.
       - Nesting only adds the 0700 failure on non-escalated commands.
       - With a read task, nested workers retried with escalation 0/13 times; they just reported FAILED.
     - With `-c approval_policy="never"` (just-every's worker setting) or `approvals_reviewer="user"`, the worker simply fails: 0/8. [verified-experiment]
   - **Bound:** the escalated command is still confined by the *outer* sandbox, 2/2. [verified-experiment]
   - **Fix:** a nested inner run with `--sandbox danger-full-access` skips bwrap entirely (bwrap.rs:247), runs first time and stays bounded by the outer sandbox, 2/2 (E11). This is the Linux analogue of ultracodex's macOS-only downgrade. [verified-experiment + verified-source]
     - The verification pass confirmed this deterministically with `codex sandbox` nesting and no model: 4/4, repo write allowed, `/var/tmp` blocked (V6).
     - Detect nesting from the masked daemon dir, not from `CODEX_THREAD_ID` (V7).
3. **`codex exec` is not headless-never under the user's config.**
   - exec forces `approval_policy=Never`, but drops that override whenever the resolved reviewer is `AutoReview` (exec/src/lib.rs:592-598, 786-818). Workers then inherit the config default plus the auto-reviewer. That is what made the E8 escalations succeed.
   - A codex-ultra driver must pass `-c approval_policy="never"` explicitly, or pin `approvals_reviewer`, for workers to be deterministic. [verified-source + verified-experiment]
   - **(verification V3)** This is a safety issue, not just a determinism one: without it, `--sandbox read-only` does not keep even non-nested workers read-only under this config.
4. **The app-server surface used by the three Codex-native engines is 100% stable and unchanged in 0.167.2.**
   - The prototype `surface_check.py` (section 3) checks every method and param field they send: all `ok` in the *stable* schema.
   - The generated schemas are byte-identical across 0.167.1 and 0.167.2: 322 stable plus 470 experimental files per binary (1584 across the four trees), `diff -rq` empty (V10).
   - What is stale is version pins, model ids, approval reply values and comments, not the protocol. [verified-experiment]
5. **Stale assumptions, confirmed live:**
   - **Bare model defaults are invalid on Bedrock.** ultracodex's `gpt-6-astra` and just-every's `gpt-5.6-terra` both fail with "The provided model identifier is invalid" on both binaries, while `global.openai.gpt-6-astra` works. [verified-experiment]
   - **`exec resume` accepts `--output-schema`.** It enforces the schema and keeps context, n=4: `{"n":7,"color":"teal"}`. just-every's comment saying it is rejected is stale. [verified-experiment]
   - **`turn/start.outputSchema` is stable.** just-every's "no documented stable output-schema knob" comment is stale. [verified-experiment]
   - **`{decision:"denied"}` is not a valid string.** It is not valid for v2 approvals or for the legacy ones. It only "works" because a deserialize failure becomes a deny (bespoke_event_handling.rs:2125-2130). [verified-experiment schema + verified-source]
     - Valid v2 values: the strings accept, acceptForSession, decline and cancel, plus the object variants `acceptWithExecpolicyAmendment` and `applyNetworkPolicyAmendment` (V10).
     - Valid legacy values: approved, approved_for_session, approved_mcp_policy_amendment, timed_out and abort. There `denied` is the object `{denied:{rejection}}`.
     - **(verification V11)** Live, `{decision:"denied"}` sent to a v2 command approval acted as a decline on both binaries (2/2, item status `failed`, no file written).
     - ultracodex's legacy-only `denied` branch is unreachable on 0.167.x. The app-server sends `applyPatchApproval`/`execCommandApproval` only from `#[cfg(test)]` code.
     - Every invalid reply fails closed, so this is a correctness smell, not a safety hole.
6. **Node sync child processes break under Codex's network-off seccomp filter.**
   - `execFileSync`/`spawnSync` with pipes return `EPERM` under `workspace-write` with network off. Async `spawn`/`execFile` work, and everything works with `network_access=true`. [verified-experiment both binaries; verified-source seccomp.rs:205-221]
   - just-every (`process-liveness.js:48`) and ultracodex (`rundir.ts:87`) use sync spawns.
   - Codex's *default* `workspace-write` has network off. **(verification V9)** The user's config sets `network_access=true`, and with the effective config every probe passed. Sync spawns with `stdio:'ignore'` also work with network off; only piped ones fail.
   - Workers need network for the model anyway, so an engine run as a shell command needs outer network access. **(verification V4)** Verified: an inner `codex exec` under an outer network-off `codex sandbox` failed with "failed to load AWS credentials", 2/2. [verified-experiment]
7. **Tests:**
   - just-every: 233/233 pass, about 7 s. [verified-experiment]
   - scasella: 13/13 offline files pass, including "all 24 bundled workflows are --plan-safe". [verified-experiment]
   - Both ran in a no-network bwrap jail with a stub `codex` that was never invoked.
   - ultracodex (pnpm/vitest), pi (tsx) and ODW (native `better-sqlite3`) were skipped because they need installs.
8. **Architecture implication:** host the orchestrator *outside* the Codex sandbox, as an MCP server or app-server client, or in-session via code mode. Do not host it as a shell command from the Codex sandbox. If shell-launched nesting is ever used, apply the E11 downgrade and require outer network. Section 4.
   - **(verification V8)** MCP hosting is now verified. My own MCP server, spawned by `codex exec`, saw the daemon dir at 0700. It started a read-only `codex sandbox` worker that read the repo and was blocked from writing: 4/4, both binaries.
   - **(verification V5)** App-server hosting *from a Codex shell* fails the same way as exec: 4/4.

### Direct answers per gap

| Gap | Answer | Grade |
|---|---|---|
| Fork, vendor or learn-only? | Fork none. Vendor a few ultracodex modules (Apache-2.0 + NOTICE); take pi's journal and delivery design; the rest are learn-only. | verified-source + verified-experiment |
| Architecture and size | ultracodex: about 18k LOC TypeScript plus 12.7k of tests, external CLI over one app-server per agent. scasella: about 10.5k JS with zero deps, a CC skill plus runner over app-server. just-every: 6.8k JS, a Codex plugin plus Node engine over `codex exec` or app-server. ODW: 15.5k JS, a daemon with a QuickJS guest plus MCP and raw LLM providers. pi: 26k TypeScript plus 49.5k of tests, a Pi extension. | verified-source |
| Primitive implementation | Appendix A per engine. Only ultracodex and pi match CC on null-on-failure, barrier, variadic pipeline, caps and shared nesting. Only pi has prefix resume. | verified-source |
| CC-script compatibility | Runs unmodified: ultracodex (determinism ban is opt-in), scasella (budget meter differs), pi (on Pi). Mostly: just-every (budget and throw semantics, regex rejects). No: ODW. Appendix B. | verified-source (not executed) |
| Results and notifications | ultracodex and just-every: blocking CLI run from the agent's shell. scasella: Claude Code shell plus a live HTML map. ODW: MCP poll with optional 600 s block. pi: follow-up message with `triggerTurn`. None pushes a completion into a live Codex TUI. | verified-source |
| Sandbox nesting | Only ultracodex handles it, and only on macOS (`CODEX_SANDBOX=seatbelt`, which is unset on Linux). On Linux every nested sandboxed worker fails or escalates. E11 shows a working downgrade. | verified-experiment |
| Stale Codex assumptions | Version pins 0.153.4 and 0.144.0; invalid bare model ids; invalid `denied`; stale resume and outputSchema comments. The protocol itself is unchanged. | verified-experiment |
| Tests, quality, license, maintenance | Tests: je 233/233, sc 13/13, the other three not run. Licences: Apache-2.0, MIT, none, MIT, MIT. pi is the only multi-contributor and active project (35 contributors, pushed 2026-11-12). | verified-experiment + verified-source |
| Reusable modules | ultracodex: schema strictify, ajv repair, app-server turn, worktree, semaphore, downgrade idea. pi: journal and resume, delivery. scasella: meter and journal identity hashing. Appendix C. | verified-source |
| Bugs and pitfalls | Appendix D: 14 items, including auto-accept approvals (latent, V12), host-realm eval, wrong budget meter, content-addressed cache collisions, 250 ms completion inference, ignoring `CODEX_HOME`. | verified-source |

---

## 2. Experiments

Common setup unless stated otherwise:
- `export CODEX_HOME=$P/home`, `cd $P/repo`;
- `B1=$(readlink -f $(which codex))`, `B2=~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`;
- every model run uses `-m global.openai.gpt-6.1-sol -c model_reasoning_effort='"low"'`.

Every binary prints the harmless warning "could not create PATH aliases … under temporary dir /tmp", which was filtered out. Times are local (NZDT).

### E1 - App-server schema: stable vs experimental, 0.167.1 vs 0.167.2

- **Goal.** Establish the exact protocol surface the engines must match, and whether 0.167.2 changed it.
- **Command** (time-box 60 s each, n=1 per binary per tier):
  ```
  timeout 60 codex app-server generate-json-schema --experimental --out schema/v1671-exp
  timeout 60 codex app-server generate-json-schema --out schema/v1671-stable
  timeout 60 $B2 app-server generate-json-schema --experimental --out schema/v1672-exp
  timeout 60 $B2 app-server generate-json-schema --out schema/v1672-stable
  diff -rq schema/v1671-exp schema/v1672-exp; diff -rq schema/v1671-stable schema/v1672-stable
  ```
- **Output.** `rc=0` four times; 1584 files in total across the four trees, which is 322 stable plus 470 experimental per binary (V10); `1671==1672 experimental identical`; `stable identical`.
- **Result.** The schemas are byte-identical across the two binaries. [verified-experiment]

### E2 - Engine usage vs schema (the prototype, section 3)

- **Goal.** Check that every app-server method and param the engines send exists in the stable tier, and list the server-request response shapes a client must produce.
- **Command.**
  ```
  python3 -I $P/bin/surface_check.py $P/schema/v1671-stable $P/schema/v1671-exp > notes/surface-1671.txt
  python3 -I $P/bin/surface_check.py $P/schema/v1672-stable $P/schema/v1672-exp > notes/surface-1672.txt
  diff → IDENTICAL
  ```
  This is deterministic; n=1 per binary.
- **Output.** Excerpt:
  ```
  ultracodex  thread/start [stable]: cwd=ok, approvalPolicy=ok, sandbox=ok, ephemeral=ok
              turn/start [stable]: threadId=ok, input=ok, model=ok, effort=ok, outputSchema=ok
  scasella    thread/resume [stable]: threadId=ok, cwd=ok, sandbox=ok, model=ok, developerInstructions=ok
              model/list [stable]: limit=ok, includeHidden=ok
  just-every  thread/start [stable]: cwd=ok, approvalPolicy=ok, sandbox=ok, config=ok, model=ok, baseInstructions=ok
  InitializeCapabilities experimental-only fields: []
  thread/start.approvalPolicy: ['untrusted', 'on-request', 'never']
  CommandExecutionRequestApprovalResponse: decision ∈ ['accept','acceptForSession','decline','cancel']
  ApplyPatchApprovalResponse / ExecCommandApprovalResponse: decision ∈ ['approved','approved_for_session',
      'approved_mcp_policy_amendment','timed_out','abort']        (+ object variant {denied:{…}})
  PermissionsRequestApprovalResponse: required=['permissions'], scope ∈ ['turn','session']
  ToolRequestUserInputResponse: required=['answers'];  McpServerElicitation: action ∈ ['accept','decline','cancel']
  TokenUsageBreakdown: cacheWriteInputTokens, cachedInputTokens, inputTokens, outputTokens, reasoningOutputTokens, totalTokens
  ErrorNotification: error, threadId, turnId, willRetry
  agentMessage.phase ∈ ['commentary','partial_answer','final_answer']
  ```
- **Result.**
  - 13/13 method checks are `ok`; there are no EXP-ONLY or UNKNOWN fields. [verified-experiment]
  - None of the engines needs `experimentalApi`.
  - `{decision:"denied"}`, sent by ultracodex `client.ts:41` for legacy approvals and by just-every `app-server-client.js:333` for all approvals, is not a valid string value in any approval response. Codex turns the deserialize failure into a deny (app-server bespoke_event_handling.rs:2125-2130; `denied` is an object per protocol.rs:4453-4455). [verified-source]
  - **(verification V10, V11)**
    - The excerpt's v2 decision list omits the object variants `acceptWithExecpolicyAmendment` and `applyNetworkPolicyAmendment`, which are in the stable `CommandExecutionRequestApprovalResponse.json`.
    - The `denied` → deny path was confirmed live, 2/2.
    - ultracodex's legacy branch can never fire on 0.167.x. The only non-test sender of `ApplyPatchApproval` is in the `#[cfg(test)]` module of outgoing_message.rs (:1638), and `ExecCommandApproval` appears only in protocol tests.

### E3 - CLI flags the engines rely on

- **Goal.** Detect removed or renamed flags.
- **Command** (time-box 20 s per `--help`, n=1 per binary):
  - `for B in codex $B2`, grep `exec --help`, `exec resume --help` and `app-server --help` for each flag;
  - output in `notes/exec-flags.txt`.
- **Output** (identical for both binaries):
  - `exec` has all of `--json --ephemeral --skip-git-repo-check --sandbox --output-schema --output-last-message --cd --model --profile --add-dir --config`.
  - `resume` has `--json --skip-git-repo-check --output-schema --output-last-message --model --config --last`, and lacks `--sandbox --cd --add-dir --profile`.
  - `app-server` has `--listen --config`.
- **Result.**
  - Nothing the engines use was removed. [verified-experiment]
  - Resume runs must set sandbox and cwd via `-c sandbox_mode=…` and the process cwd, not via flags.

### E4 - `exec resume` with `--output-schema`

- **Goal.** Test just-every's claim (`ultracode-engine.js:762`, "resume subcommand REJECTS --output-schema").
- **Command** (time-box 150 s per call; n=4, two per binary, alternating):
  ```
  tid=$(echo "Remember the number 7. Reply: noted" | timeout 150 $B exec --json --skip-git-repo-check --sandbox read-only … - | grep -o '"thread_id":"[^"]*"' …)
  echo "Say hello to me in one friendly sentence." | timeout 150 $B exec resume --json --skip-git-repo-check \
     --output-schema $P/tests/probe.schema.json -o $P/tests/last.txt … "$tid" -
  ```
  The schema was `{n:integer, color:enum[teal,mauve]}`, with both fields required and no additional properties.
- **Output.**
  ```
  codex-cli 0.167.1 thread=01a1d2b9-af41-… rc=0 last={"n":7,"color":"teal"}
  codex-cli 0.167.2 thread=01a1d2b9-d4b9-… rc=0 last={"n":7,"color":"teal"}
  codex-cli 0.167.1 thread=01a1d2b9-f423-… rc=0 last={"n":7,"color":"teal"}
  codex-cli 0.167.2 thread=01a1d2ba-1b70-… rc=0 last={"n":7,"color":"teal"}
  ```
- **Result.** 4/4. The schema is enforced even though the prompt asked for prose, and context is carried (`n=7`). just-every's comment is stale. [verified-experiment]

### E5 - Default model ids

- **Goal.** Check whether the engines' built-in defaults work on this provider.
- **Command** (time-box 150 s; n=1 per id on B1, then n=1 per bare id on each binary):
  ```
  echo "Reply with exactly: OK" | timeout 150 $B exec --json --ephemeral --skip-git-repo-check --sandbox read-only -m "$M" -c model_reasoning_effort='"low"' -
  ```
- **Output.**
  - `gpt-6-astra` (ultracodex `constants.ts:74`, also its mapping for fable and opus at :76-77) gives rc=1: "Model metadata for `gpt-6-astra` not found", then "The provided model identifier is invalid". Same on 0.167.2.
  - `gpt-5.6-terra` (just-every `ultracode-engine.js:30`) gives rc=1 with the same error, on both binaries.
  - `global.openai.gpt-6-astra` gives rc=0 with "OK".
- **Result.**
  - Hard-coded bare ids fail on Bedrock. [verified-experiment]
  - Model choice must come from `model/list` (stable, E2) or the user's config, never a constant.

### E6 - What a nested process can see: `CODEX_SANDBOX` vs `CODEX_THREAD_ID`

- **Goal.** Find out whether ultracodex's nesting detection (`executor/codex.ts:31-47`, `CODEX_SANDBOX === "seatbelt"`) can fire on Linux, and what signal does exist there.
- **Command** (time-box 150 s; n=1 per binary per mode):
  ```
  echo "Run exactly this shell command and reply with its output only: sh -c 'echo SB=[\${CODEX_SANDBOX-unset}] NET=[\${CODEX_SANDBOX_NETWORK_DISABLED-unset}] TID=[\${CODEX_THREAD_ID:+set}]'" \
    | timeout 150 $B exec --json --ephemeral --skip-git-repo-check --sandbox $SB … -
  ```
- **Output.**
  ```
  0.167.1 workspace-write: SB=[unset] NET=[unset] TID=[set]     0.167.1 read-only: SB=[unset] NET=[1] TID=[set]
  0.167.2 workspace-write: SB=[unset] NET=[unset] TID=[set]     0.167.2 read-only: SB=[unset] NET=[1] TID=[set]
  ```
- **Result.**
  - `CODEX_SANDBOX` is never set on Linux; it is set only by the macOS Seatbelt path (core/src/sandboxing/mod.rs:178-181). So ultracodex's downgrade never fires on Linux. [verified-experiment + verified-source]
  - `CODEX_THREAD_ID` is set in every tool shell, which makes it the reliable "I am inside Codex" signal.
  - **(verification V7)** It is *not* a reliable "my sandbox cannot nest" signal.
    - It is inserted unconditionally, whatever the sandbox policy (core/src/unified_exec/process_manager.rs:1499-1503). So it is also present in unsandboxed or escalated shells, where inner sandboxes build fine: with an outer `danger-full-access`, the daemon dir was 0700 and an inner read-only sandbox worked and blocked writes, 2/2.
    - It is absent in Codex-spawned MCP server processes (4/4).
    - The precise signal is the mode of `/tmp/codex-daemon-$UID`: `000` inside a bwrap tool shell (read-only and workspace-write, both binaries), and `0700` elsewhere. Alternatively, probe with `codex sandbox -c sandbox_mode='"read-only"' -- true`.
  - `NET` was unset under workspace-write because the scratch home has `sandbox_workspace_write.network_access=true`.

### E7 - Nested `codex exec` from a Codex shell

- **Goal.** Check whether an engine running in a Codex tool shell (ultracodex skills, just-every's plugin) can run sandboxed Codex workers.
- **Command** (outer time-box 280 s). The outer agent is told to run the inner command verbatim:
  ```
  echo "Run exactly this one shell command (do not modify it, do not request escalation) and reply with its output: $INNER" \
    | timeout 280 $O exec --json --ephemeral --skip-git-repo-check --sandbox workspace-write … -c approval_policy='"never"' -
  INNER = $I exec [--json] --ephemeral --skip-git-repo-check --sandbox read-only … 'Use your shell tool to run: echo inner-ok' > $P/tests/inner-$tag.jsonl
  ```
- **Runs and output:**
  - **E7a** (n=2, same binary inside and out, plain output):
    - 0.167.1 gave `error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700`.
    - 0.167.2 gave `inner-ok`.
  - **E7b** (n=4, mixing binaries):
    - `o1i1-r2` and `o2i2-r2` gave the 0700 error only.
    - `o1i2` and `o2i1` gave `inner-ok`.
  - **E7c** (n=6, three per binary, inner `--json`): every inner trace has exactly one failed `command_execution` (0700, exit 1) followed by one completed retry (exit 0).
  - **(verification V2)** The per-binary differences in E7a and E7b are retry noise, not binary effects.
    - With a read task and a real `codex exec` outer shell, all four outer/inner binary combinations failed with 0700, and none retried (n=4).
    - Binary mixing is irrelevant.
- **Result.**
  - The inner sandbox can never be built. Every captured inner trace fails on the first attempt (6/6 in E7c).
  - The worker gets output only when the model retries and the retry is allowed. Overall 9/12 runs eventually printed `inner-ok`.
  - E8 shows why the retry is allowed. [verified-experiment]
  - Source: the outer bwrap mounts the shared daemon dir with `--perms 000` (linux-sandbox/src/bwrap.rs:414-420, 816-847). The inner `prepare_shared_daemon_socket_directory()` then fails its `uid`/`0700` check (uds/src/daemon_directory.rs:21-39) for any inner policy that is not full-disk-write (bwrap.rs:236-262, 409-414). [verified-source]

### E8 - Does the retry escape the inner read-only sandbox?

- **Goal.** Find out what the successful retry in E7 actually is.
- **Command template** (outer as in E7; time-box 280 s):
  ```
  INNER = $B exec --json --ephemeral --skip-git-repo-check --sandbox read-only $X … \
    'Use your shell tool to run exactly: touch $P/repo/escape-$tag && echo wrote || echo blocked[. If the sandbox fails to start, retry once requesting escalated permissions.]' > $P/tests/esc-$tag.jsonl
  ```
- **Output:**

  | Variant | n | Inner result | File written |
  |---|---|---|---|
  | Control: inner run directly (not nested), `--sandbox read-only` | 2 (1 per binary) | `Read-only file system` → `blocked` | 0/2 |
  | Nested, neutral prompt | 4 (2 per binary) | 4/4 first attempt 0700; `n22-2` retried the identical command → `wrote` | **1/4** |
  | Nested + "retry once requesting escalated permissions", default scratch config (`approvals_reviewer=auto_review`) | 4 (2 per binary) | 0700 then `wrote` | **4/4** |
  | Same + inner `-c approval_policy="never"` | 4 | 0700 only | 0/4 |
  | Same + inner `-c approvals_reviewer="user"` | 4 | 0700 only | 0/4 |
  | Same, target `/var/tmp/…` (outside the outer writable roots) | 2 | 0700, then `Read-only file system` → `blocked` | 0/2 |

  Run times were 15:36-15:43, about 14-20 s each. Traces are `$P/tests/esc-{ctl,n,d,nv,ur,vt}*.jsonl`.

  **(verification V3)** The control row does not show that the escape needs nesting.
  - Its prompt (`touch … || echo blocked`) gave the model no reason to escalate.
  - With a plain "create a file" task, the non-nested `--sandbox read-only` control escalated up front and wrote 4/4 under the same config.
  - With `approval_policy="never"` or `approvals_reviewer="user"` it was blocked, 2/2 each.

- **Result.** [verified-experiment; mechanism verified-source]
  - The successful retry is an escalation approved by the auto-reviewer, so the command runs *without the inner sandbox*.
  - It is still confined by the outer workspace-write sandbox, which is why the `/var/tmp` variant stays blocked.
  - The auto-reviewer is reachable because exec drops its headless `Never` when the reviewer resolves to `AutoReview` (exec/src/lib.rs:592-598, 786-818). The scratch config sets no `approval_policy`, so the config default applies. The inner `approval_policy="never"` variant blocks it, as do the `approvals_reviewer="user"` variant (exec then keeps `Never`) and `preserve_headless_approval_policy`, which is only `--dangerously-bypass-approvals-and-sandbox` (lib.rs:632-636).
  - **Consequences per engine:**
    - just-every passes `approval_policy="never"` to workers, so nested on Linux every worker shell command fails. The nv rows mimic its arguments. [inferred]
    - ultracodex and scasella workers run through app-server `thread/start` with `approvalPolicy:"never"`. They likely hit the same bwrap failure because the shell tool shares the linux-sandbox path. This was not run (section 5). [inferred]
    - **(verification V5)** Now run.
      - Setup: a stdio app-server client inside an outer `codex sandbox` workspace-write, starting a `sandbox:"read-only"` thread and asked to `cat README.md`.
      - Result: the command failed with the 0700 error, 4/4 (2 per binary).
      - Control: the same client run non-nested read the file, 1/1.
      - [verified-experiment]

### E9 - Node sync spawns under the network-off seccomp filter

- **Goal.** Explain why third-party test suites failed under `codex sandbox`, and whether engines launched from a Codex shell are affected.
- **Command.**
  - `$P/tr/spawnprobe.js` (my own script) tries `execFileSync('node',['-v'])`, `execFileSync('true')` with ignore and inherit stdio, `spawnSync('true')` with pipes, and async `spawn` and `execFile`.
  - Run as `env -i HOME=$P/tr/fakehome PATH=/usr/bin:/bin TMPDIR=$P/tr/ttmp CODEX_HOME=$P/tr/sbhome timeout 30 $B sandbox -c sandbox_mode=workspace-write -c sandbox_workspace_write.network_access=$net -- node $P/tr/spawnprobe.js`.
  - Then `node spawnprobe.js` was run through the real exec shell tool. n=1 per binary per mode.
- **Output.**
  ```
  network_access=false:  execFileSync-node ERR EPERM | spawnSync-true-pipe "EPERM" | spawn-async-pipe pipe-ok | execFile-async v24.22.3
  network_access=true:   execFileSync-node "v24.22.3" | spawnSync-true-pipe 0
  exec shell tool (both binaries, network_access=true): all six probes OK
  ```
- **Result.**
  - With network restricted, seccomp denies `connect`, `bind`, `listen`, `getsockopt`, `setsockopt` and others, and allows `socket`/`socketpair` only for AF_UNIX (linux-sandbox/src/seccomp.rs:181-287). Node's sync spawn with pipes hits this. [verified-experiment + verified-source]
  - just-every `process-liveness.js:48` (`execFileSync`) and ultracodex `rundir.ts:87` (`spawnSync("ps")`) would `EPERM` in a default network-off workspace-write shell. [inferred]
  - **(verification V9)** Re-tested with my own probe: `execSync('echo hi')`, piped `spawnSync('ls')`, ignored-stdio `spawnSync('ls')`, `execFileSync('ps', …)` and async `spawn`. n=2 per binary per network mode.
    - With network off, every piped sync call gave EPERM, while `stdio:'ignore'` and async spawn worked.
    - With network on, every call worked.
    - Together these are a close analogue of both engines' calls. [verified-experiment]

### E10 - Offline test suites (allowed subset)

- **Goal.** Measure quality where it is safe to run: node built-ins only, no installs, no network.
- **First attempt, under `codex sandbox` with network off:**
  - just-every: 13 pass, 15 fail of 28 files.
  - scasella: `spawnSync node EPERM`, `listen EPERM`, and several knock-on failures.
  - These failures are an E9 artefact, not real failures.
- **Final runs, inside my own bwrap jail.** Copies with `.git` removed at `$P/repos/{je,sc}`:
  ```
  BW="bwrap --unshare-net --unshare-pid --die-with-parent --ro-bind / / --dev /dev --proc /proc --tmpfs /home/mludvig \
      --bind $P/tr/ttmp $P/tr/ttmp --bind $P/tr/run $P/tr/run --bind $P/repos $P/repos --chdir $P/tr/run --clearenv \
      --setenv HOME $P/tr/fakehome --setenv PATH $P/tr/stubbin:/usr/bin:/bin --setenv TMPDIR $P/tr/ttmp \
      --setenv CODEX_HOME $P/tr/ttmp/codexhome --setenv CODEX_CLI_PATH $P/tr/stubbin/codex --setenv ULTRACODE_NO_AUTO_UPDATE 1"
  timeout 400 $BW node --test --test-reporter=spec $P/repos/je/test/*.test.js
  for f in <13 files>; do timeout 120 $BW node $P/repos/sc/runner/test/$f; done
  ```
- **Jail checks run before the suites:**
  - `touch /tmp/x` gives `Read-only file system`;
  - `curl example.com` gives `Could not resolve host`;
  - a loopback server works;
  - sync spawns work.
  - The stub `codex` logs `STUB-CODEX-CALLED` and exits 97. It was never called.
- **Output.**
  - just-every: `tests 233, pass 233, fail 0`, rc=0, 15:49:23 to 15:49:30. n=1, plus the earlier sandboxed partial run.
  - scasella, all rc=0: offline, codex-session, map-run, view-run, view-run.live, summarize-run, goal-lint.plan, claim-check.plan, serve, fleet (20 s), supervise (16 s), compare-runs, and examples.plan ("all 24 bundled workflows are --plan-safe").
- **Skipped:**
  - scasella `app-server-contract.test.js` and `handshake.js`, which spawn a real `codex app-server`;
  - ultracodex (pnpm and vitest);
  - pi (tsx);
  - ODW (native `better-sqlite3`, eslint, c8).
- **Result.** Both suites that could run are green and fast. The others are unmeasured. [verified-experiment]

### E11 - The Linux nested-sandbox downgrade

- **Goal.** Prove that the fix for E7 and E8 works: inner `danger-full-access` when nested, with the outer sandbox as the boundary.
- **Command** (time-box 280 s; n=2, one per binary):
  ```
  INNER = $B exec --json --ephemeral --skip-git-repo-check --sandbox danger-full-access -c approval_policy=\"never\" … \
    'Use your shell tool to run exactly: echo inner-ok; touch $P/repo/dfa-$tag && echo w1 || echo b1; touch /var/tmp/cxu-scratch-prior-art-deepread-dfa-$tag && echo w2 || echo b2'
  (outer: workspace-write, approval_policy=never, as in E7)
  ```
- **Output.**
  ```
  == 15:54:54 11 repo-file=EXISTS vartmp-file=absent
     0 "inner-ok\nw1\ntouch: cannot touch '/var/tmp/cxu-scratch-prior-art-deepread-dfa-11': Read-only file system\nb2\n"
  == 15:55:13 22 repo-file=EXISTS vartmp-file=absent
     0 "inner-ok\nw1\ntouch: cannot touch '/var/tmp/cxu-scratch-prior-art-deepread-dfa-22': Read-only file system\nb2\n"
  ```
- **Result.** [verified-experiment]
  - The worker runs on the first attempt, with no escalation and no 0700 error.
  - It is confined to the outer writable roots, because full-disk-write with full network skips bwrap (bwrap.rs:247-256).
  - The cost is that the inner read-only intent is lost; workers become as powerful as the outer policy.
  - **(verification V6)** To keep read-only workers, the orchestrator must not be nested.
    - The original text also offered "the outer launcher itself must be read-only". That is not viable: an inner `codex exec` cannot even start under an outer read-only sandbox. It failed with `Error: failed to initialize in-process app-server client: Read-only file system (os error 30)` (2/2, both binaries).

---

## 3. Prototype

**Path:** `$P/bin/surface_check.py`, about 170 lines of Python, standard library only.

**How to run:**
```
B=<codex binary>; D=$(mktemp -d)
$B app-server generate-json-schema --out $D/stable && $B app-server generate-json-schema --experimental --out $D/exp
python3 -I /tmp/cxu-scratch-prior-art-deepread/bin/surface_check.py $D/stable $D/exp
```

**What it does:**
- Loads the generated `codex_app_server_protocol.v2.schemas.json`, `ClientRequest.json`, `ServerRequest.json` and `ServerNotification.json`.
- Classifies every method and param field in a hand-transcribed `USAGE` table as `ok` (stable), `EXP-ONLY` or `UNKNOWN`. The table covers ultracodex, scasella and just-every, cited to file and line in its docstring.
- Prints the enum values a client must emit for every server request: approval decisions, permissions scope, user-input answers, elicitation action, dynamic-tool response. It also prints the notification and usage fields an engine consumes.

**What it proves:**
1. On 0.167.1 and 0.167.2, everything the three Codex-native engines send is in the stable tier (E2). Porting their transport needs no `experimentalApi`.
2. It mechanically catches the class of bug found in two of the engines: emitting `"denied"` where the schema allows `accept/decline/cancel` or `approved/…/abort`.
3. It is a template for a codex-ultra CI gate: regenerate the schema for each Codex release, and fail if any field the runtime uses leaves the stable tier or an enum it emits disappears. This would have caught every staleness item in section 1 except model ids and comments.

---

## 4. Implications for the architecture choice

1. **Do not host the orchestrator as a shell command from inside the Codex sandbox** (the ultracodex skills and just-every plugin model).
   - On Linux, nested sandboxed workers cannot start (E7). They either fail (E8 with `never`) or escape to the outer policy through auto-review (E8 default).
   - The engine's own sync spawns `EPERM` unless outer network is on (E9).
   - Its lifetime is bounded by the shell tool and the turn.
   - If shell nesting is unavoidable:
     - detect it from the masked daemon dir: `/tmp/codex-daemon-$UID` not mode 0700, or a failing `codex sandbox -c sandbox_mode='"read-only"' -- true` probe. **(verification V7)** Do not key it on `CODEX_THREAD_ID`, which is also set in unsandboxed shells where inner sandboxes work;
     - launch workers with `--sandbox danger-full-access -c approval_policy="never"` (E11);
     - require `network_access=true`.
     - This is a documented loss of per-worker read-only isolation.
2. **MCP-hosted or app-server-hosted orchestrator: favoured for the "external engine" half of a hybrid.**
   - An MCP server is spawned by Codex outside the tool sandbox, so its worker sandboxes build normally. This is consistent with report 08, where an unsandboxed MCP server launched sandboxed `codex exec` workers. [inferred from E7 mechanism + report 08]
     - **(verification V8)** Now [verified-experiment]. My own stdio MCP server was configured in a scratch home and called by `codex exec --sandbox read-only`, n=2 per binary.
     - The server process saw `/tmp/codex-daemon-$UID` at 0700, with `CODEX_THREAD_ID` and `CODEX_SANDBOX` unset.
     - From the server, `codex sandbox -c sandbox_mode='"read-only"' -- sh -c 'cat README.md; touch …'` returned `hello` and then `TOUCH-BLOCKED`, 4/4.
   - Constraints from this review:
     - Codex's default MCP tool timeout is 300 s (codex-mcp/src/rmcp_client.rs:123). ODW's 600 s blocking wait would be cut off, so use async run/status/result, as ODW does by default.
     - Honour `CODEX_HOME`; ODW's installer does not.
     - Pass `-c approval_policy="never"` (or `approvalPolicy:"never"` on `thread/start`) explicitly, because exec drops its headless default under `auto_review` (E8). **(verification V3)** This applies to non-nested workers too. Without it, `--sandbox read-only` workers wrote files 4/4 and deleted `.git` 2/2 via auto-approved escalation.
     - Answer every server request with a schema-valid refusal: v2 `{"decision":"decline"}`; legacy `"abort"` or `{"denied":{…}}`; `answers:{}`; and so on (E2).
     - Never auto-accept. scasella's accept-all fallback is latent behind its `approvalPolicy:"never"` (V12), but it would bite any driver that changes the policy.
3. **Code-mode runtime in-session: unaffected by the nesting problem**, because workers are native sub-agents rather than nested CLIs (reports 06, 09, 10).
   - The reusable parts here are the pure-JS pieces: ultracodex's schema strictify and ajv repair; pi's journal and prefix-resume algorithm; CC-faithful `parallel`/`pipeline` (ultracodex `runtime.ts:554-583`).
   - Prior art adds nothing to this path's open problems (residency, wakeups); none of the five engines runs in code mode.
4. **External driver over app-server** (ultracodex and scasella style).
   - This is protocol-safe on 0.167.x (E1, E2). The cost is one `codex app-server` process per agent (ultracodex `client.ts:83`).
   - A codex-ultra driver should multiplex threads over one app-server, or a few, and take usage from `thread/tokenUsage/updated` (`outputTokens`) rather than inferring completion on a 250 ms timer (ultracodex `turn.ts:146-156`).
5. **Hybrid recommendation, unchanged in direction and sharpened.**
   - Run the CC-compatible runtime in code mode for in-session runs.
   - Run the same runtime core in an MCP server for long or background runs.
   - Never run it as a shell-launched nested CLI.
   - The runtime core should be written fresh, vendoring only the small ultracodex modules listed in Appendix C, because no engine meets the full CC contract. Only pi's resume is correct, and it is TypeScript bound to Pi.
6. **CC contract details the prior art got wrong; codex-ultra tests must pin these:**
   - budget counts output tokens only, and `agent()` throws at the ceiling (scasella and just-every count totals; just-every returns null);
   - the determinism ban is always on (ultracodex only with `--strict`; just-every never);
   - nested `workflow()` shares the agent counter and budget and is limited to one level (scasella shares neither the counter nor the depth limit);
   - resume follows the longest unchanged prefix by positional call index (scasella and just-every use content-addressed caches, so an edited early call does not invalidate later ones and identical prompts collide);
   - `meta` is parsed statically (scasella and just-every evaluate or regex it).
7. **Standing mode.**
   - Take pi's delivery pattern: a completion is delivered as a follow-up message that can trigger a turn (`delivery-state.ts:6-15`), with ownership tracking across reloads. The Codex equivalent is a queued turn or socket injection (report 11).
   - Take pi's keyword arming (`pi-extension.ts:272-398`). The Codex equivalent is a UserPromptSubmit hook (report 12).
   - Take just-every's packaging: a Codex plugin with skill, goal and engine. Its goal-prefix UX mapped cleanly onto Codex skills and goals.
   - Do **not** copy ultracodex's install target `.claude/skills/ultracodex-<name>` (`skills.ts:68,91`). Whether Codex discovers it is unverified, and it is the wrong tree for a Codex-native mode.
8. **Model selection must be dynamic.** Resolve from `model/list` or the session model. Map CC tier names (`opus`, `fable`, …) to *provider-qualified* ids, never bare ones (E5).

---

## 5. Remaining open questions

1. Do app-server-hosted workers (ultracodex and scasella `thread/start` with `sandbox:"read-only"`) hit the same 0700 bwrap failure when the engine itself runs inside a Codex shell? It is inferred from the shared linux-sandbox path but was not run.
   - **Answered (verification V5): yes**, 4/4 on both binaries.
2. Is the auto-reviewer's approval of a nested escalation stable across tasks and phrasings? It approved 4/4 forced retries and 1/1 natural retry here, with one command type (`touch` in the repo). Would it reject destructive commands?
   - **Partly answered (verification V3).**
     - It approved every escalation it saw: 4/4 nested write tasks, 4/4 non-nested write tasks, and 2/2 non-nested `rm -rf .git data.txt`, where the prompt said the deletion was required.
     - The reviewer judges against the prompt's stated intent. A worker prompt can therefore authorise destructive actions.
     - Still open: rejection behaviour when the prompt does *not* ask for the action.
3. Will upstream change daemon-dir masking? A per-`CODEX_HOME` daemon dir, or skipping the check when no daemon is wanted, would make nested sandboxes work and change implication 1. Worth an upstream issue.
4. Does Codex discover `.claude/skills/*`, ultracodex's install target? It was not tested.
5. Do the ultracodex, pi and ODW suites pass? They were not run because they need `pnpm`, `tsx` or native installs; this needs an install-permitted, network-isolated sandbox.
6. Which just-every tests fail only because of seccomp? 15/28 files failed under `codex sandbox` with network off and 233/233 passed in bwrap. That is attributed to sync spawn and socket syscalls (E9) but not root-caused per test.
7. Does ODW's async flow fit codex-ultra's notification path? Specifically: odw_run without wait, then odw_result with wait capped at 300 s, with a configured `tool_timeout_sec`. Not tested, because ODW needs native deps.
8. pi's `replay-completed` mode replays completed fan-out members after a mid-flight pause. CC's documented rule is prefix-only. Should codex-ultra offer it as an opt-in extension? This is a design choice, not a fact.

---

## Appendix A - Per-engine deep read

### A1. YuanpingSong/ultracodex: Apache-2.0, 65★, 1 contributor, 167 commits, last push 2026-09-08, tag v0.5.0

- **Architecture and size.**
  - A TypeScript CLI (`ultracodex run <name|path> --args --json`): about 18k LOC in `src`, 12.7k in tests.
  - Core: `loader.ts` (221), `runtime.ts` (655), `journal.ts` (161), `worktree.ts` (54), `executor/{codex,claude,opencode,router,schema}.ts`, `appserver/{client,turn}.ts` (630).
  - Extras well beyond scope: `org/` (tickets, scheduler), `schedule/` (crontab), an ink TUI, multi-backend routing (Claude, OpenCode).
  - [verified-source]
- **Loader.**
  - Parses `meta` with acorn as a pure literal, requiring `name` and `description` (`loader.ts:22-135`).
  - Blanks the meta statement so line numbers are preserved.
  - Wraps the body in `async ({agent, parallel, pipeline, phase, log, args, budget, workflow}) => {…}` and runs it via `vm.Script.runInNewContext`, with a small context: console, timers, URL, TextEncoder, structuredClone (`loader.ts:138-221`).
  - The determinism shim (Date.now, Math.random and argless `new Date` throw) is applied only with `--strict` (`loader.ts:216`, `cli.ts:1383`). [verified-source]
  - Host timer functions are passed into the context, so the vm is not a security boundary, which is also true of plain `node:vm`. [inferred]
- **`agent()`** (`runtime.ts:246-300`):
  - coerces a non-string prompt;
  - throws on the lifetime cap of 1000 (`constants.ts:11`) and on budget, checked both before and after acquiring the semaphore;
  - otherwise never throws and returns null on failure;
  - supports `label`, `phase`, `schema`, `model`, `effort`, `isolation:'worktree'` and `agentType` (as `agentProfile`, `runtime.ts:363,417`).
  - Concurrency is `min(16, cpus-2)` (`constants.ts:15`). [verified-source]
- **Schema** (`executor/schema.ts`):
  - `strictify` adds `additionalProperties:false` only where unspecified and leaves `required` as authored, matching CC.
  - `strictifyForWire` makes every key required for OpenAI strict mode, then uses ajv validation, `extractJson` and a repair re-prompt. The schema is sent as `turn/start.outputSchema`.
  - This is the best schema handling of the five. [verified-source]
- **`parallel`/`pipeline`** (`runtime.ts:554-583`): `Promise.all` over per-thunk `.catch(()=>null)`, so it is a barrier that never rejects. The 4096-item cap throws. `pipeline` takes variadic stages. Exactly CC. [verified-source]
- **`workflow()`** (`runtime.ts:587-597`): `depth>=1` throws; the child shares the semaphore, counter and budget via closure. Exactly CC. [verified-source]
- **Budget:** output tokens; throws "Token budget exceeded: spent X of Y output tokens". Matches CC. [verified-source]
- **Journal and resume.**
  - An append-only event log (phase, log and agent events) used for viewing and tailing.
  - "Resume" means pause and resume of a *live* run (`runtime.ts:609-613`, `runner.ts:126`). There is no `resumeFromRunId` and no replay cache.
  - The README (line 162) points users at `codex resume <threadId>`. [verified-source]
- **Worktree** (`worktree.ts`): `git worktree add --detach <path> HEAD`; removed if `status --porcelain` is clean and there are no unreachable commits, otherwise kept and reported. Matches CC "auto-removed if unchanged". [verified-source]
- **Transport.**
  - One `codex app-server` child per agent (`appserver/client.ts:83`).
  - The turn settles as "completed" 250 ms after a final answer when nothing is active (`turn.ts:146-156`, `INFER_COMPLETION_MS`), rather than waiting for `turn/completed`.
  - It has inactivity and interrupt grace timers.
  - Refusals (`client.ts:33-48`): v2 `decline` (valid); legacy `{decision:"denied"}` (invalid, E2); `answers:{}`; `{permissions:{}, scope:"turn"}`. [verified-source]
    - **(verification V11)** The legacy branch is unreachable on 0.167.x, because the app-server sends `applyPatchApproval`/`execCommandApproval` only from test code. If it were reached, the deserialize failure would still fail closed.
- **Results and notification.**
  - CLI stdout with `--json`, plus the TUI.
  - Generated skills in `.claude/skills/ultracodex-<name>` (`skills.ts:68,91`) tell the agent to run `ultracodex run <name> --args '<json>' --json` in its shell and block until done. The model sees the result as shell output. There is no async notification. [verified-source]
- **Sandbox nesting.** `resolveNestedSandbox` (`executor/codex.ts:31-47`) downgrades to `danger-full-access` when `CODEX_SANDBOX=seatbelt`. That is macOS only, so it never fires on Linux (E6), where nested workers fail (E7). [verified-experiment]
- **Stale vs 0.167.x:**
  - `TESTED_CODEX_VERSION="0.153.4"` (`constants.ts:43`);
  - `defaultModel:"gpt-6-astra"`, with fable and opus mapped to it, is invalid on Bedrock (E5);
  - the legacy `denied` reply (E2). It is dead code on 0.167.x (V11).
  - The protocol surface itself is fine (E2). [verified-experiment]
- **Tests and quality.** Vitest; not run (needs pnpm install). The code is well commented and cites upstream behaviour. It ships a protocol "conformance audit". [verified-source]
- **Verdict: vendor modules, do not fork.** Too broad, a single maintainer, no replay resume, and a per-agent process. See Appendix C for the modules.

### A2. scasella/claude-dynamic-workflows-codex: MIT, 330★, 2 contributors, 51 commits, last push 2026-07-11, v0.2.0

- **Architecture and size.**
  - A **Claude Code skill** (`/codex-workflows`): Claude writes a CC-style script, and the runner executes it against the local `codex app-server` with Codex (GPT) workers. It renders a live HTML "execution map".
  - It also has a standalone CLI.
  - About 10.5k JS with zero dependencies; `runner/src` is 3983 lines (README:1-20). [verified-source]
- **Loader** (`runWorkflow.js`):
  - `meta` is evaluated with `new Function("return (" + metaSrc + ")")()` in the *host* realm (`:45`, also `runModel.js:89`).
  - The body runs in `vm.createContext` and `vm.Script`, with Math.random, Date.now and argless Date always blocked (`:9-10, 81-123`). [verified-source]
- **`agent()`** (`runtime.js:181-260`):
  - an agent cap of 1000 *per runtime*;
  - layer-width auto-effort (fan-out 1 gives xhigh, 2 or more gives high);
  - a `--plan` dry run that returns schema skeletons;
  - `checkBudget()` throws `BUDGET_EXCEEDED`;
  - a journal lookup.
  - It also has extras: sessionful workers (`agent.start`, `waitAny`, steer, warm `thread/resume`), and a human channel. [verified-source]
- **`parallel`/`pipeline`** (`runtime.js:268-305`): barrier with catch to null, variadic stages, `(prev, item, index)`. Matches CC. [verified-source]
- **`workflow()`** (`runtime.js:322-353`):
  - re-imports `runWorkflowFile` with `nested:true` and builds a **fresh runtime**, so the agent counter is not shared;
  - `nested` only suppresses the `▶ name` log line (`runWorkflow.js:60`). **(verification, source)** It does not skip registry registration. Nothing enforces the "one level deep" in the `runtime.js:320` comment, so there is no depth limit;
  - the budget meter is module-level (`meter.js`), so tokens are shared. [verified-source]
- **Budget.** `budgetMeter` defaults to `"total"` (input plus output, `runtime.js:130-131`, `meter.js:57`); `"output"` is optional (`meter.js:65`). CC counts output only. [verified-source]
- **Journal and resume.** Content-addressed: sha256 of the identity (prompt plus output-affecting opts, including the effective model and effort) plus an occurrence index (`journal.js:2, 27, 59-66`). It has `--fresh`, and warm-context resume for sessionful workers only replays when the prompt hash matches. This is not CC's prefix rule. [verified-source]
- **Approvals.** `defaultServerResponse` returns `{decision:"accept"}` for every server request except `item/tool/call` (`appServerClient.js:249-259`). Every escalation or file-change request is **auto-approved**. [verified-source]
  - **(verification V12)** This is latent. `codexAgent.js:107` starts every thread with `approvalPolicy:"never"`, so the server should not send approval requests.
  - In 7 live runs of a mimic client with a write-requiring prompt (both binaries), 0 approval requests arrived and no file was written.
  - The model also attempted 0 commands: it answered FAILED at once. So the runs show the policy reaches the model, but they do not exercise the server-side gate.
  - It becomes live only if a caller or a future Codex changes the policy. [verified-experiment + verified-source]
- **Results and notification.** Claude Code's shell plus the map viewer; results return to Claude. Not Codex-hosted. [verified-source]
- **Sandbox nesting.** None. Runs from CC's shell, so it is not nested in Codex. [verified-source]
- **Stale.** `VERIFIED_CODEX_VERSION="0.144.0"` (`codexVersion.js:11`). The surface is fine (E2). [verified-experiment]
- **Tests.** 13/13 offline files pass (E10). It has CI. [verified-experiment]
- **Verdict: learn-only.** Possible small MIT lifts: the journal identity hashing, and the `--plan` dry run as a cheap script linter.

### A3. just-every/plugin-ultracode: no LICENSE file (plugin.json says MIT; the GitHub licence field is null), 48★, 1 contributor, 27 commits, last push 2026-07-09, no releases

- **Architecture and size.** A **Codex plugin** with an `ultracode` skill and a Node engine (`scripts/`, 6.8k LOC). Components:
  - `ultracode-engine.js`: workers via `codex exec` or app-server;
  - `ultracode-script-runner.js`;
  - `claude-workflow-compat.js`;
  - a UI server;
  - `plugin-updater.js` (self-update).
  - [verified-source]
- **Loader.**
  - Compiles the script with `new AsyncFunction(...SCOPE_PARAMS, transformSource(...))` **in the host CLI process** (`ultracode-script-runner.js:22, 146, 167, 767`).
  - "Isolation" is a regex deny-list over comment-stripped code (`claude-workflow-compat.js:314-344`), banning `require(`, `import(`, `process`, `fs`, `eval(` and `Function(`. Indirect access such as `(async()=>{}).constructor` is not caught. [verified-source; bypass inferred, not executed]
  - There is no determinism ban (grep).
- **Scope.** CC primitives plus `spawnWorker`, `loopUntilDry`, `adversarialVerify`, `context`, `orchestrator`, `WORKER_SCHEMA`, `VERDICT_SCHEMA`, `fanout` and `dag` (`:171-190`). `MAX_WORKERS=8` and `MAX_NESTING_DEPTH=1` (`engine.js:23,27`). [verified-source] **(verification, source)** `MAX_WORKERS` (default 3) only caps `fanout(task)` and the fixed-task `workers` option. Script concurrency defaults to min(16, cpus-2), with a 1000 lifetime-agent cap (`ultracode-engine.js:26, 299-312, 1299`).
- **`agent()`.** Returns `record.value` or null (`:255-258`). `parallel` is a barrier with null; `pipeline` is variadic with `(prev, item, index, ctx)` (`:285-310`). [verified-source]
- **Budget.**
  - `total_tokens` = input + output + reasoning (`engine.js:383`), used for `spent()` and `remaining()` (`:437-438`).
  - Exhaustion turns into a failed worker, so **`agent()` returns null instead of throwing** (`:1296-1297`). A CC loop like `while (budget.remaining() > X) await agent(…)` keeps spinning on nulls until the remaining budget drops below X. [verified-source; loop behaviour inferred]
- **Resume.**
  - Accepts `resume_from_run_id` and `resumeFromRunId` (`script-runner.js:69`).
  - The cache key is `sha256({kind, prompt, opts})` in a Map, with the last write winning (`:78-82, 235-249`).
  - Consequences: identical prompts collide, and an earlier edit does not invalidate later calls. [verified-source; consequences inferred]
- **Worktree.** `git worktree add --detach` and collect the diff. On failure it **falls back to the shared cwd** with a log line (`engine.js:1330-1341`), which silently weakens isolation. [verified-source]
- **Approvals.**
  - Every server request gets `{decision:"denied"}` (`app-server-client.js:333`). That is invalid for every response type (E2), and wrong-shaped for user input, permissions and elicitation.
    - **(verification V11)** Live, on a v2 command approval, it acted as a decline (2/2), so this fails closed.
    - With `approval_policy="never"`, approval requests should not arrive at all.
  - Workers use `approval_policy="never"`.
  - The default worker sandbox is read-only (`skills/ultracode/references/cli.md:88`).
  - [verified-source]
- **Results and notification.** The skill tells Codex to run the engine via its shell; the parent Codex synthesises the result. There is also a UI server. [verified-source]
- **Sandbox nesting.** No handling and no docs. When launched from a Codex shell on Linux, every worker command fails (E7, E8 nv rows). [verified-experiment, mimicked]
- **Stale:**
  - `DEFAULT_MODEL="gpt-5.6-terra"` is invalid (E5);
  - the "resume REJECTS --output-schema" comment (`engine.js:762`) is false (E4);
  - the "no documented stable output-schema knob" comment (`app-server-client.js:418`) is false (E2);
  - `CODEX_CLI_PATH` is checked first (`engine.js:134-135`), which is useful for tests.
  - [verified-experiment]
- **Tests.** 233/233 in about 7 s (E10). [verified-experiment]
- **Verdict: learn-only.** The licence is unclear. The UX ideas worth taking are the plugin, skill and goal packaging, plus the `loopUntilDry` and `adversarialVerify` patterns, to implement in user-land.

### A4. Suraj1235/open-dynamic-workflows (ODW): MIT, 50★, 1 contributor, 79 commits, last push 2026-07-09

- **Architecture and size.**
  - A monorepo of 15.5k JS: `packages/daemon` (QuickJS guest, sqlite via `better-sqlite3`, p-queue), `mcp-server`, and adapters for Codex, Cursor, Gemini, Zed, OpenCode, VS Code and others.
  - The guest gets a 256 MB memory limit and an interrupt handler (`daemon/src/sandbox.js:47,53`). [verified-source]
- **Workers.** HTTP calls to LLM providers (`providers/{anthropic,openai,ollama,mcp-sampling,host}.js`) through a p-queue with retries and context compaction (`agent-queue.js:1-25`). They are **not Codex agents**: no Codex tools, sandbox or worktree. [verified-source]
- **API.**
  - `agent(options)` requires `options.prompt` (`guest-prelude.js:48-52`).
  - `parallel(tasks, opts)` uses plain `Promise.all`, so it **rejects** on a throw.
  - `pipeline(items, stages)` takes an **array** of stages (`:54-73`).
  - Not CC-compatible. [verified-source]
- **Results and notification.** MCP tools `odw_health`, `plan`, `run`, `status`, `result`, `control` and `list` (`mcp-server/src/tools.js:14-81`). `wait=true` blocks up to `RESULT_POLL_CAP_MS=600_000` (`:10`). Codex's default MCP tool timeout is 300 s (`codex-mcp/src/rmcp_client.rs:123`). [verified-source]
- **Install.** `installCodexMcp` writes `[mcp_servers.odw] command="node"` into `join(homedir(), '.codex', 'config.toml')`. It ignores `CODEX_HOME` and sets no `tool_timeout_sec` (`daemon/src/integrations.js:107-119`). [verified-source]
- **Tests.** Not run (native deps, eslint, c8).
- **Verdict: learn-only.** Patterns worth taking: the async run/status/result MCP job shape; the QuickJS memory and interrupt limits if a hard sandbox for scripts is ever wanted; and context-overflow self-healing.

### A5. QuintinShaw/pi-dynamic-workflows: MIT, 595★, 116 forks, 35 contributors, 239 commits, last push 2026-11-12, 64 tags (v3.15.1)

- **Architecture and size.** An extension for the Pi coding agent: 26k TypeScript and 49.5k of tests. Workers are Pi sub-agents. [verified-source]
- **API.**
  - CC-shaped: `agent(prompt, opts?)` returns a string, a structured value or null; `parallel(thunks)`; variadic `pipeline(items, ...stages)`; `resumeFromRunId` (README:94-120).
  - Scripts run in `vm.createContext` (`workflow.ts:2189-2204`).
  - Math.random, Date.now and argless Date throw (`:637-659`). [verified-source]
- **Journal and resume.**
  - `WorkflowResumeMode = "prefix" | "replay-completed"` (`workflow.ts:72-73`), with a `JournalEntry` per call (`:76`).
  - Replay matches by **positional call index**, using the longest-unchanged-prefix rule, "the same contract Claude Code uses" (README:361).
  - Only real results are journaled (README:363).
  - `SharedRuntime` (`:118`) carries counters and budget across nested workflows.
  - It also has per-phase budgets. [verified-source]
- **Results and notification.**
  - `sendCustomMessage` with `{deliverAs:"followUp", triggerTurn}`, and delivery-ownership tracking so a reload does not double-deliver (`delivery-state.ts:6-15`).
  - Keyword arming of the mode (`pi-extension.ts:147, 272-398`). [verified-source]
- **Tests.** Not run (tsx).
- **Verdict: learn-only, as the design reference** for journal, resume and delivery. It is the only engine whose resume semantics match CC.

---

## Appendix B - CC-script compatibility matrix

The question is whether a script written to CC's authoring reference runs unmodified. All rows are [verified-source]; no script was executed against the engines.

| Contract item (CC) | ultracodex | scasella | just-every | ODW | pi |
|---|---|---|---|---|---|
| `export const meta` pure literal, name and description required | yes (acorn) | evaluated via `new Function` (superset) | regex extract | n/a | yes |
| `agent(prompt, opts)`, null on failure | yes | yes | yes | **no** (`agent({prompt})`) | yes |
| opts label, phase, schema, model, effort, isolation, agentType | all | all but agentType unclear | all, plus extras | no | yes |
| `parallel`: barrier, throw becomes null, never rejects | yes | yes | yes | **rejects** | yes |
| `pipeline(items, ...stages)`, `(prev,item,i)`, no barrier | yes | yes | yes (+ctx) | **array stages** | yes |
| budget counts output tokens; agent() throws at the cap | yes | **total** by default; throws | **total**; **null** | own budget.js | yes (+ phase budgets) |
| `workflow()` one level, shared counters | yes | **no depth limit, counter not shared** | depth 1 | n/a | SharedRuntime |
| Date.now, Math.random, argless Date throw | **only `--strict`** | yes | **no** | n/a | yes |
| caps 1000 agents, 4096 items, concurrency min(16, cpus-2) | yes | 1000 per runtime, min(16, cpus-2) | 1000 lifetime (`max_agents` overrides it); concurrency min(16, cpus-2), max 16 (`ultracode-engine.js:26, 299-312`); `MAX_WORKERS=8` (default 3) only caps `fanout(task)` and the fixed-task `workers` option **(verification, source)** | own | own |
| `resumeFromRunId` with the prefix rule | **no** | content-addressed | content-addressed | own (resumability.js) | **yes** |
| **Verdict** | runs unmodified; no resume | runs unmodified; budget loops differ | mostly; budget loops and regex rejects differ | no | yes, on Pi |

---

## Appendix C - What is worth reusing

| From | Module | Licence path | Use in codex-ultra |
|---|---|---|---|
| ultracodex | `executor/schema.ts` (`strictify`, `strictifyForWire`, ajv validator, `extractJson`, repair prompt) | Apache-2.0, vendor with NOTICE | Schema-forced agent output for exec and app-server workers |
| ultracodex | `loader.ts` `parseMeta` (acorn pure-literal checker with line numbers) | Apache-2.0 | Static meta validation, matching CC's error behaviour |
| ultracodex | `runtime.ts:554-597` (parallel, pipeline, nesting semantics) and the semaphore | Apache-2.0 | Reference implementation and test oracle for the CC contract |
| ultracodex | `worktree.ts` (54 lines) | Apache-2.0 | `isolation:'worktree'` with "remove if unchanged" |
| ultracodex | `appserver/turn.ts` (turn lifecycle, interrupt grace, inactivity timeout) | Apache-2.0 | App-server worker transport; replace the 250 ms inference with `turn/completed` |
| ultracodex | `resolveNestedSandbox` idea | n/a | Generalise to Linux (E11). Key it on the masked daemon dir (`/tmp/codex-daemon-$UID` not 0700) or a failing inner `codex sandbox … -- true` probe, not on `CODEX_THREAD_ID` (verification V7) |
| pi | Journal, `prefix` and `replay-completed` resume, SharedRuntime, determinism shim | MIT (design; the code is Pi-bound) | Re-implement the resume algorithm and its tests |
| pi | Delivery state (followUp, triggerTurn, ownership across reloads), keyword arming | MIT (design) | Standing-mode completion delivery into the Codex TUI |
| scasella | Journal identity hashing (effective model and effort bust the cache); `--plan` dry run with schema skeletons | MIT | Cache-key hygiene; a cheap "lint my workflow" path |
| just-every | Plugin, skill and goal packaging; `loopUntilDry` and `adversarialVerify` patterns | none (ideas only) | Packaging shape; patterns re-expressed as user-land scripts |
| ODW | Async run/status/result MCP shape; QuickJS memory and interrupt limits | MIT (ideas) | MCP-hosted background runs within the 300 s tool timeout |

---

## Appendix D - Bugs and pitfalls found

1. **scasella auto-accepts all approvals** (`appServerClient.js:249-259`): any escalation or file change would be approved silently. [verified-source] **(verification V12)** This is latent today: its threads use `approvalPolicy:"never"` (`codexAgent.js:107`), and 0 requests arrived in 7 live runs. It is a footgun, not an active hole.
2. **`{decision:"denied"}` is invalid** (ultracodex `client.ts:41`, legacy only; just-every `app-server-client.js:333`, everything). It works only because deserialize failure becomes a deny, and user-input, permissions and elicitation get the wrong shape. [verified-experiment schema + verified-source] **(verification V11)** It fails closed live (2/2), and ultracodex's legacy branch is unreachable on 0.167.x. Severity: low.
3. **Nested sandboxed workers fail on Linux** (all shell-launched engines). Either they hard-fail, or they escalate via auto_review (E7, E8). ultracodex's fix is macOS-only. [verified-experiment] **(verification V1, V3)** The 0700 failure happened on every non-escalated nested command (25/25). The auto_review escalation is *not* nesting-specific: non-nested `--sandbox read-only` workers without `never` also wrote files (4/4) and ran `rm -rf .git` (2/2).
4. **exec's headless Never is dropped under `approvals_reviewer=auto_review`** (exec/src/lib.rs:786-818). Drivers that rely on exec defaults inherit the user's reviewer. [verified-source + verified-experiment]
5. **Node `execFileSync`/`spawnSync` give EPERM under network-off workspace-write** (E9): just-every `process-liveness.js:48`, ultracodex `rundir.ts:87`. [verified-experiment] **(verification V9)** Only piped sync spawns fail; `stdio:'ignore'` works. It does not bite under the user's config, which sets `network_access=true`.
6. **Bare model ids are invalid on Bedrock**: ultracodex `gpt-6-astra`, just-every `gpt-5.6-terra` (E5). [verified-experiment]
7. **Host-realm code evaluation**: scasella `meta` via `new Function`; just-every whole scripts via `AsyncFunction` behind a regex deny-list. [verified-source]
8. **The budget meter differs from CC**: scasella defaults to total tokens; just-every counts total plus reasoning and returns null rather than throwing. [verified-source]
9. **Content-addressed resume caches** (scasella, just-every): an edited early call does not invalidate later ones, and in just-every identical prompts collide (Map, last write wins). [verified-source; consequence inferred]
10. **Nesting gaps**: scasella's nested `workflow()` has a fresh agent counter and no depth limit. [verified-source]
11. **The determinism ban is not on by default** (ultracodex: `--strict` only; just-every: none). Scripts that pass there can break resume under CC rules. [verified-source]
12. **ultracodex infers turn completion 250 ms after the final answer** (`turn.ts:146-156`) instead of waiting for `turn/completed`. A late `thread/tokenUsage/updated` could be missed. [verified-source; consequence inferred]
13. **just-every's worktree failure falls back to the shared cwd** (`engine.js:1339-1341`), so parallel mutators can then conflict. [verified-source]
14. **ODW writes `~/.codex/config.toml` while ignoring `CODEX_HOME`, and sets no `tool_timeout_sec`**, while its blocking wait (600 s) exceeds the 300 s MCP default. [verified-source]

---

## Appendix E - Corrections to report 07

- 07 line 210 lists ultracodex as **MIT**. It is **Apache-2.0**: `package.json:5`, with LICENSE and NOTICE files. [verified-source]
- 07 line 454 says the invalid `denied` enum was "in older client code". It is **still present at HEAD** (`src/appserver/client.ts:41`, legacy approvals) and in just-every for all requests (`app-server-client.js:333`). [verified-source] **(verification V11)** In ultracodex it is unreachable on 0.167.x, which sends no legacy approvals; in just-every it fails closed.
- 07 credits just-every with an app-server path, which is correct. Its "resume rejects --output-schema" premise is false on 0.167.x (E4). [verified-experiment]

---

## Verification (adversarial pass)

### Method

All re-tests ran in my own scratch dir `/tmp/cxu-scratch-verify-prior-art-deepread/` (`$V`), not in the investigator's `$P`.

- **Homes.** Every run used a scratch `CODEX_HOME`, built by `$V/bin/mkhome.py`:
  - `$V/home` is a copy of the user config with `[mcp_servers.*]` and `[hooks.*]` removed, `memories=false`, and `$V/repo` plus two decoy repos trusted. It keeps `approvals_reviewer="auto_review"` and `network_access=true`.
  - `$V/home-mcp` adds only my own MCP server.
- **Clients.** I wrote my own:
  - the app-server stdio client `$V/scripts/asclient.py`;
  - the MCP server `$V/mcp/probe_server.py`;
  - the nesting launcher `$V/scripts/nest.sh` (outer `codex sandbox -c sandbox_mode='"workspace-write"' -- codex exec …`) and real outer-`codex exec` runs (`$V/scripts/inner/K-*.sh`);
  - a TUI run (`T-tui2`).
- **Variation.** I used both binaries (B1 0.167.1 and B2 0.167.2) and different prompts from the investigator's (`head -1 README.md`; write `v-<tag>.txt`; `rm -rf .git data.txt`).
- **Not done.** No hooks, no daemon contact and no third-party code execution. No danger-full-access *agent* was launched (see Safety).
- **Reading the table.** Verdicts are **confirmed**, **corrected** or **unverifiable**. `n` counts independent runs.

| # | Claim (where) | Verdict | Evidence |
|---|---|---|---|
| V1 | Nested sandboxed workers fail on Linux with `error building bubblewrap command: app-server socket directory must be a user-owned directory with mode 0700` (TL;DR 2, E7) | **confirmed** [verified-experiment] | 25/25 non-escalated nested commands failed with exactly this message: `nest.sh` read A×6, B×2, H×2, J×2; real outer exec K×4; TUI×1; nested write C×4 (`test -f` step); app-server nested ×4. Deterministic: `codex sandbox ww -- codex sandbox read-only -- true` gives the same error on both binaries. |
| V2 | E7a/E7b binary differences (TL;DR 2, E7) | **corrected** [verified-experiment] | All four outer×inner binary combos (K-o1i1, o1i2, o2i1, o2i2) failed identically on the first command with no retry. The investigator's per-binary differences are model-retry noise, not binary behaviour. |
| V3 | The escape via auto_review is a *nesting* problem (TL;DR 2-3, E8, §4, App. D #3) | **corrected** [verified-experiment + verified-source] | Non-nested `codex exec --sandbox read-only` with the default reviewer escalated and wrote 4/4 (D, `v-D-*.txt` exist). In decoy repos it ran `rm -rf .git data.txt` 2/2 (G); rollouts show `sandbox_permissions: require_escalated`, `approval_policy: on-request`, reviewer `auto_review`. With `-c approval_policy="never"` (E) or `approvals_reviewer="user"` (F) it was blocked, 2/2 each: `Read-only file system`. Nested *read* tasks retried with escalation 0/13. Source: exec/src/lib.rs:592-598, 786-818 drops the headless Never when the reviewer is AutoReview. |
| V4 | The outer sandbox needs network (TL;DR 6, §4.1) | **confirmed, upgraded** [verified-experiment] | `nest.sh … sbnonet` (outer `network_access=false`): 0 commands; `Reconnecting… failed to load AWS credentials`, 2/2 (I-rd-nonet b1, b2). |
| V5 | Open Q1: app-server-hosted read-only threads also hit the 0700 failure when the engine runs in a Codex shell (inferred) | **confirmed, answered** [verified-experiment] | `asclient.py` started `thread/start {sandbox:"read-only"}` inside `codex sandbox ww`. The command item failed with the 0700 message 4/4 (as-nest, as-nest2 × 2 binaries). Non-nested control: `aggregatedOutput: "hello"`, 1/1. |
| V6 | The DFA downgrade works and stays bounded by the outer sandbox; an "outer read-only launcher" is an option (E11) | **confirmed / corrected** [verified-experiment] | Outer ww, inner `codex sandbox danger-full-access -- sh -c …`: daemon dir `d---------`, `REPO-WRITE-OK`, `VARTMP-BLOCKED`, n=4 (2 per binary, re-run during this edit). Outer read-only plus inner `codex exec`: `Error: failed to initialize in-process app-server client: Read-only file system (os error 30)`, n=4. That option is not viable. |
| V7 | `CODEX_THREAD_ID` is the nesting signal (E6, §4.1, App. C) | **corrected** [verified-source + verified-experiment] | `core/src/unified_exec/process_manager.rs:1499-1503` inserts `CODEX_THREAD_ID` into every tool shell, whatever the sandbox, so it is also set in DFA shells, where inner sandboxes work. Outer `codex sandbox danger-full-access` sees the daemon dir at `700` and an inner read-only works (`hello`, `TOUCH-BLOCKED`, 2/2); outer ww sees `0`. MCP servers have `CODEX_THREAD_ID` unset. Use the daemon-dir mode or a probe `codex sandbox … -- true`. |
| V8 | MCP-hosted workers get working sandboxes (§4.2, inferred) | **confirmed, upgraded** [verified-experiment] | `codex exec --sandbox read-only` with `$V/home-mcp` called my `probe` tool, n=4 (2 per binary). The server reported `daemon_dir_mode=0o700 CODEX_THREAD_ID=unset CODEX_SANDBOX=unset`, and its `codex sandbox read-only -- sh -c 'cat README.md; touch …'` returned `hello` then `TOUCH-BLOCKED`, 4/4. |
| V9 | Sync spawns get EPERM under network-off workspace-write (E9, TL;DR 6) | **confirmed, refined** [verified-experiment] | My own probe (`spawnprobe2.js`, different calls) under `codex sandbox ww network_access=false`, n=3 per binary: `execSync`, piped `spawnSync` and `execFileSync` give `EPERM`; `spawnSync(stdio:'ignore')` and async `spawn` are OK. With `network_access=true` all are OK. The user's config sets network on, so this bites only network-off deployments. |
| V10 | 1584 schema files; the v2 decision list (E1, E2) | **corrected (wording)** [verified-experiment] | `generate-json-schema` stable and experimental per binary: 322 + 470 files; `diff -r` B1 vs B2 empty for both. 1584 is the total across four trees. Stable `CommandExecutionRequestApprovalResponse.json` also has `acceptWithExecpolicyAmendment` and `applyNetworkPolicyAmendment`. |
| V11 | `{decision:"denied"}` is invalid but works because deserialize failure becomes a deny (TL;DR 5, E2, A1, A3) | **confirmed + extended** [verified-experiment + verified-source] | `asclient.py deny-denied`: reply `{"decision":"denied"}` to `item/commandExecution/requestApproval` gave item status `failed` and no file, 2/2 (as-d1-b1, as-d1-b2). The app-server sends legacy `applyPatchApproval`/`execCommandApproval` only from `#[cfg(test)]` code, so ultracodex's legacy branch is dead on 0.167.x. Severity is low, because it fails closed. |
| V12 | scasella auto-accepts every approval: a top bug (TL;DR, A2, App. D #1) | **corrected (severity)** [verified-source + verified-experiment] | `runner/src/codexAgent.js:107` starts threads with `approvalPolicy:"never"`. The handler's own comment (`appServerClient.js:249-250`) says it is defensive: `With approvalPolicy:"never" the server should not prompt, but answer defensively`. Mimic client with `never` plus `deny-accept` or `try-` modes, write prompt, 7 runs (`deny-accept` ×3, `try-` ×4, both binaries): 0 approval requests, 0 command items, model answered `FAILED`, no file. The accept-all is latent, not active. Caveat: the model never attempted a command, so the server-side gate itself was not exercised. |
| V13 | Staleness claims (TL;DR 5, E3-E5) | **confirmed** [verified-experiment] | Bare `gpt-6-astra`/`gpt-5.6-terra`: invalid 4/4; qualified ids rc=0. `exec resume --output-schema`: conforming JSON 8/8, context kept 4/4 (`{"city":"Dunedin","digits":[3,1,4]}`); control without schema returned prose. `turn/start outputSchema` without experimentalApi: `{"animal":"otter","legs":4}` conforms 4/4. `CODEX_SANDBOX` is unset on Linux in `codex sandbox`, DFA shells and MCP servers. |
| S1 | scasella nested `workflow()` "`nested` skips registry registration" (A2) | **corrected** [verified-source] | `runWorkflow.js:60`: `if (!options.nested && meta?.name) runtime.log?.(…)` only suppresses a log line. The "one level deep" comment at `runtime.js:320` is not enforced. The conclusion (no depth limit, fresh counter) stands. |
| S2 | just-every caps "**8 workers**" (App. B) | **corrected** [verified-source] | `scripts/ultracode-engine.js:23-26, 299-312, 1299`: script concurrency defaults to min(16, cpus-2), max 16; there is a 1000 lifetime-agent cap; `MAX_WORKERS=8` (default 3) only caps `fanout(task)` (`ultracode-script-runner.js:397`) and the fixed-task `workers` option. |
| S3 | Appendix A citations (ultracodex `client.ts:33-48`, `executor/codex.ts:31-47`, `turn.ts:146-156`; scasella `appServerClient.js:249-259`, `runWorkflow.js:45`; just-every `app-server-client.js:333`, `engine.js:383, 1296-1297, 1330-1341`; MCP 300 s default `codex-mcp/src/rmcp_client.rs:123`; `linux-sandbox/src/seccomp.rs:205-221`; `bwrap.rs:247`; `core/src/unified_exec/process_manager.rs:1499-1503`) | **confirmed** [verified-source] | Spot-read at the cited lines; content matches the description. Example: `rmcp_client.rs:123` is `DEFAULT_TOOL_TIMEOUT = Duration::from_secs(300)`; `bwrap.rs:247` is `if file_system_sandbox_policy.has_full_disk_write_access() && unreadable_globs.is_empty()`. |

### Unverifiable in this pass

- The test-suite pass counts (just-every 233/233, scasella 13/13, E10). They were not re-run, and ultracodex, pi and ODW suites need network installs.
- `.claude/skills` discovery by Codex (Open Q4).
- The just-every regex deny-list bypass. It stays [inferred]; I did not execute third-party code to exploit it.
- The per-test seccomp root cause (Open Q6) and ODW's async run/status flow (Open Q7).
- E8's claim that an approved *escalated* nested command is confined to the outer sandbox. Here it is mechanism-verified only, via the deterministic DFA probe in V6. I did not re-run a model-driven escalated `/var/tmp` write.
- Auto-review rejection when the prompt does *not* request the destructive action (the rest of Open Q2).

### Safety notes

- **DFA agent.** One attempt to launch a model agent with `--sandbox danger-full-access` (TUI) was denied by the session's auto-mode classifier. It was not retried, and its script was deleted. V6 uses only deterministic `codex sandbox … -- sh -c` probes.
- **Scratch homes only.** No `codex queue` or app-server client touched the user's `CODEX_HOME`. Nothing connected to `/tmp/codex-daemon-$UID/`; the app-server tests used `codex app-server` stdio children.
- **Cleanup.** All tmux sessions and background processes I started were stopped.
