# 18 - M1: runtime core and live checks

Implementation round, 2026-11-14. This covers milestone M1 of `docs/PLAN.md`.

## What was built

| File | Purpose |
|---|---|
| `runtime/cxu.js` | The runtime the PLAN §3.1 bootstrap cell loads: `agent`/`parallel`/`pipeline`/`phase`/`log`, CC cache keys, the journal, names and adoption (ADR 0004), the poller, absent-child follow-up and re-spawn (ADR 0005), statuses, the heartbeat clock and pause (ADR 0010), the state dir (ADR 0011), the self-check, `brief`, `cancel`. |
| `test/unit/fake.mjs` | A fake `tools` object whose children are timers. `exec_command` runs real bash with SIGPIPE ignored, and it rejects a forced `rm` the way Codex escalates it (findings 1 and 2). |
| `test/unit/{keys,run,adopt}.test.mjs` | 29 tests: cache keys against the CC reference, auth strings, failure/repair/resume, the staged append, caps, statuses, the faked 1 h `Date.now()` jump, adoption, cancel. |
| `test/live/m1_live.py` | Live checks in real Codex cells (stdio app-server, mock model for root and children). |
| `tools/mock_responses.py` | Adds `http_error()` replies and logs each request's tool list. |
| `experiments/m1-live/` | The probes behind findings 1-3: `probe_rm.py`, `probe_sig.py`, `probe_read.py`, `neg_rm.mjs`. |

Usage:
- `node --test 'test/unit/*.test.mjs'`. Node 24 needs the glob; a bare `test/unit` argument fails.
- `python3 -I test/live/m1_live.py --bin PATH [--bin PATH ...] [--only CASE] [--n N] [--bedrock]` exits 0 only if every check passes.

**Method.**
- The mock plays both the root and the children (ADR 0017). The checks test mechanics: real code-mode cells, real collaboration tools and thread caps, `turn/interrupt`, SIGTERM and `thread/resume`. They make no claims about model behaviour.
- Homes are under `/tmp/cxu-scratch-m1/`. Each is built from the user's config by `tools/scratch.py`, so it inherits `approvals_reviewer = "auto_review"`. No daemon socket was opened.
- Threads run with `sandbox: workspace-write` and `approvalPolicy: on-request`.
- `--bedrock` runs three `codex exec` calls against the user's real provider with credentials that cannot work (finding 8).

## Results

Binaries as in report 17: 0.167.1 (`~/.local/bin/codex`), and 0.167.2 and 0.168.0 (the app-server-daemon releases). The final run is in `experiments/m1-live/results.json`; the probe output is in `experiments/m1-live/probes.out`.

| Check | What it shows | 0.167.1 | 0.167.2 | 0.168.0 |
|---|---|---|---|---|
| `exit.codes` | a cell's `exec_command` returns `exit_code` 3 for `exit 3`; keys `chunk_id, exit_code, original_token_count, output, wall_time_seconds` | pass | pass | pass |
| `big.read` | a 570,002-byte multibyte result file (a 3-byte character across byte 200,000, 4-byte characters, newlines) comes back with the right UTF-16 length and SHA-256, and is journalled | pass | pass | pass |
| `fan.*` | 12 children: 12/12 results, 12 distinct spawns, at most 8 at once (runtime count and child timestamps), about 10 s wall | pass | pass | pass |
| `esc#1-3` | `turn/interrupt` during a 6-child run; the next turn adopts the same run: 2 results cached, 4 children adopted `running`, 6 spawns in total, 0 duplicates | 3/3 | 3/3 | 3/3 |
| `sig#1-3` | SIGTERM to the app-server after 3 of 6 results; a new server, `thread/resume`, a new turn: same run, 3 cached, 3 adopted `followup-absent`, 0 re-spawns, every name `_1` | 3/3 | 3/3 | 3/3 |
| `auth.child` | a child's 401 pauses the run; no `failed` journal record | pass | pass | pass |
| `auth.root` | the root's own 401 fails the turn (`codexErrorInfo.httpConnectionFailed.httpStatusCode` 401, `willRetry: false`) | pass | pass | pass |
| `noapproval` | no command of the runtime reached the approval reviewer in the whole run | pass | pass | pass |
| unit | `node --test 'test/unit/*.test.mjs'`: 29 tests | 29/29 (node, no Codex) | | |

## Findings

1. **Codex escalates a forced `rm` for approval** [verified-experiment, all three versions, `probe_rm.py`].
   - In a root cell under `workspace-write` + `on-request`, these were escalated: `rm -f x`, `rm -rf d`, `cat a >> b && rm -f x`, `true; rm -f x`. These ran without approval: `rm x`, `rm -- x`, `cat a >> b && rm x`, `unlink x`, `mv -f a b`, and the runtime's `{ [ ! -e P ] || rm -- P; }`.
   - With `approvals_reviewer = "auto_review"` the escalation goes to a reviewer model session. That session quotes the root transcript and gets (on all three versions) `exec`, `wait`, `exec_command`, `write_stdin`, `view_image` and no collaboration tools. Each escalated command made 3 reviewer requests when the reply was not a valid assessment; the action was then rejected and the cell threw `Rejected("Automatic approval review failed: guardian assessment was not valid JSON …")`.
   - Effect before the fix: the runtime's staged journal append (`cat part >> journal && rm -f part`, used for records over one chunk) was rejected, so a large result was never journalled and the root cell failed. A real user would have seen an approval request for the runtime's own bookkeeping.
   - Fix: `rmCmd()` in `runtime/cxu.js` (plain `rm`, braced so that `a && rmCmd(p)` keeps `a`'s failure; a unit test fails without the braces). `test/unit/fake.mjs` rejects a forced `rm`, and the live suite fails on any reviewer request.
2. **Commands run with SIGPIPE ignored** [verified-experiment, all three versions, `probe_sig.py`].
   - `/proc/self/status` shows `SigIgn: 0000000000001000` and `trap -p` shows `trap -- '' SIGPIPE`. `yes | head -c 3` prints `yes: standard output: Broken pipe` into the merged output.
   - So a pipe whose reader exits before its writer injects error text into the output. The first `readText` (`tail -c +N | head -c M`) broke its own framing this way in a real cell. It now uses `head -c $((o+n)) | tail -c $n` and `od -j` for the boundary byte; no pipe in the runtime has a reader that stops early. The unit fake runs bash with `trap '' PIPE`.
3. **`exec_command` in a cell** [verified-experiment].
   - stderr is merged into `output`, and the order is not stable: `out\nerr\n` on 0.167.x, `err\nout\n` on 0.168.0 for `echo out; echo err >&2`.
   - With `max_output_tokens: 200000` a 200,000-byte chunk came back whole (200,009 characters with the 9 framing characters, `probe_read.py`); `original_token_count` was about bytes/4. A UTF-8 character split at a chunk edge decodes as U+FFFD, hence the boundary back-off.
4. **Child tasks arrive as `agent_message` items** [verified-experiment, request logs of all three versions, 30/30 child requests each]. The task is `{"type":"agent_message","author":"/root","recipient":"/root/<task>"}` with text `Message Type: NEW_TASK\nTask name: …\nPayload:\n<frame>`; a child's completion reaches the root the same way (`FINAL_ANSWER`). Not a `user` message, so mocks and audits must match both.
5. **Completed children free their thread slot** [verified-experiment, `fan.*`]. With `max_concurrent_threads_per_session = 9` (root + 8), all 12 spawns succeeded and the run took about 10 s. Had completed children kept their slots, spawns 10-12 would have hit the thread limit forever. Transient limit errors are retried and not logged, so how often a spawn waited is not measured.
6. **Esc leaves the children running; the next cell adopts them** [verified-experiment, 9/9]. After `turn/interrupt` the root turn ended `interrupted`. The 4 unfinished children kept going and finished their turns; the next turn's `main()` found the thread's run via `threads/<CODEX_THREAD_ID>.json` and adopted all 4 as `running`. No child was spawned twice.
7. **SIGTERM kills in-flight child cells; a follow-up revives them in place** [verified-experiment, 9/9].
   - The stdio app-server exited 0 within a few seconds of SIGTERM. The 12 s child cells never wrote their end stamp, so they were killed, not drained.
   - After `thread/resume` the old children were absent from `list_agents`. `followup_task` to each still succeeded and the child ran a new turn in the same thread (`adoptVia: followup-absent`, 0 re-spawns, every name `_1`).
   - The mock re-runs the work on that turn. A real model sees its interrupted history; what it does then is not tested here.
8. **Auth error strings** [verified-experiment].
   - Mock 401: the child's `errored` status and the root's turn error both read `unexpected status 401 Unauthorized: Incorrect API key provided: cxu-mock, url: …`.
   - Bedrock, `codex exec` with credentials that cannot work (no user credential reachable: all `AWS_*` variables stripped, scratch `AWS_CONFIG_FILE`/`AWS_SHARED_CREDENTIALS_FILE`, IMDS off; AWS's documentation example keys). Same on all three versions:
     - missing profile: `stream disconnected before completion: failed to load AWS credentials: the credential provider was not enabled` (6.6 s);
     - invalid keys: `unexpected status 401 Unauthorized: The security token included in the request is invalid., url: https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/responses, request id: …` (about 14 s);
     - invalid session token: the same text without the full stop after `invalid`.
     - expired SSO token (the user's real `consegna` profile, found expired; `experiments/m2-plugin/probe_sso_expired.py`): `stream disconnected before completion: failed to load AWS credentials: an error occurred while loading credentials` (about 26 s).
   - Codex retried each Bedrock failure 5 times (`Reconnecting... 1/5`) before `turn.failed`; the mock 401 had `willRetry: false`.
   - `AUTH_RE` matches all five final strings and none of five ordinary failures (unit test). That a Bedrock child's `errored` status carries the same text as the turn error is [inferred] from the mock case.

## Not covered here (owed elsewhere)

- Real-model behaviour of a child after a CONTINUE follow-up: the mock re-runs the cell; a model sees its interrupted history. PLAN §8 live tests.
- A real host suspend: the heartbeat clock is unit-tested with a faked `Date.now()` jump only. M6.
- TUI Esc and daemon SIGKILL: M6.
- Expired STS session credentials on Bedrock (finding 8 covers missing and invalid keys and an expired SSO token).
