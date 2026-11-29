# 0026. The install live check reads the run's rollout, not a trace

- Status: Accepted (2026-12-01). Amends ADR 0024's live check.
- Date: 2026-12-01

## Context
- Codex 0.172.0 zstd-compresses rollout-trace payloads (`payloads/000001.zst`), and the trace's event log holds only payload ids. The check searched `*.json` files, so it failed even though the hook had answered: the model's reply restated the banner.
- Python before 3.14 cannot read zstd, and a `zstd` binary is not always installed.

## Decision
- `verify()` runs `codex exec 'ultra status'` without `--ephemeral`, and with `-c sqlite_home=<temp dir>`. It passes if the hook's banner is in `<home>/sessions/**/rollout-*-<thread_id>.jsonl`, where the hook's text is a plain `developer` message. Then it deletes that rollout.
- Verified on 0.171.0 and 0.172.0. On a scratch home the run added only the rollout file, and the check removed it. With the plugin disabled, the check fails.

## Consequences
- The check leaves no thread in `codex resume`: Codex's databases go to the temp dir, and the rollout is deleted.
- It relies on the rollout's file name ending in the thread id, and on the `thread.started` event in `--json` output.

Alternatives considered:
- **A non-ephemeral run that writes to the home's databases: rejected.** It adds a thread row to `state_5.sqlite`, and the check run would then appear in `codex resume`.
- **Decoding the zstd trace: rejected.** It needs Python 3.14 or a package.
- **A receipt file written by the hook: rejected.** It proves the hook ran, not that the model saw its text.
