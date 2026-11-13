# 0003. One canonical, versioned runtime installed outside the hashed plugin dir

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
In 3/6 runs the root rewrote cells that loaded a non-canonical runtime back to the runtime the mode text names (report 15 P2e). Reconciliation therefore cannot live in an opt-in variant. Separately, any plugin update changes the plugin content hash, which silently disables its hooks until they are re-trusted (report 12 E9).

## Decision
- Ship exactly one runtime file, `cxu.js`, grown from the 452-LOC `runtime-adopt.js` (offline adopt suite 5/5).
- Install it to `~/.local/share/codex-ultra/runtime/<version>/` with a `current` symlink. FULL names the symlink path.
- Every journal records the runtime version. A resume across incompatible versions is treated as a full cache miss, and the result says so.

## Consequences
- Engine fixes need no hook re-trust.
- The runtime file is outside Codex's trust hash, so `doctor` compares its sha256 against the release manifest.

Alternatives considered:
- **Runtime inside the plugin: rejected.** Every engine fix would force a re-trust.
- **A separate adopt runtime: rejected.** The model rewrote it away (report 15).
- **Saved per-workflow runtimes: rejected** for the same reason.
