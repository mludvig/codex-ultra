#!/usr/bin/env python3
"""Offline re-implementation of Codex hook trust hashing (validated on 0.167.x, report 12; 0.168.0, plan critique).

Source: hooks/src/engine/discovery.rs (append_matcher_groups -> hook_hash), config/src/fingerprint.rs
(version_for_toml = sha256 over sorted-key compact JSON of the TOML value).

usage: hookhash.py <hooks.json> [--key-source <path-used-in-key>] [--toml]
Prints one line per handler:  <key>\t<sha256:...>
For plugin hooks, pass --key-source '<plugin>@<mkt>:hooks/hooks.json' (the key prefix) - the declaration
hash is identical; the content hash is separate (see plugin_fingerprint.rs).
"""
import json, sys, hashlib, argparse

EVENTS = {  # json name -> snake key label (hooks/src/lib.rs hook_event_key_label)
    "PreModelRequest": "pre_model_request", "PostModelRequest": "post_model_request",
    "PreToolUse": "pre_tool_use", "PermissionRequest": "permission_request", "PostToolUse": "post_tool_use",
    "PreCompact": "pre_compact", "PostCompact": "post_compact", "SessionStart": "session_start",
    "SessionEnd": "session_end", "UserPromptSubmit": "user_prompt_submit", "SubagentStart": "subagent_start",
    "SubagentStop": "subagent_stop", "Stop": "stop", "Interrupt": "interrupt",
}
# hooks/src/events/common.rs matcher_pattern_for_event
MATCHER_EVENTS = {"PreToolUse", "PermissionRequest", "PostToolUse", "SessionStart", "SessionEnd",
                  "SubagentStart", "SubagentStop", "PreCompact", "PostCompact"}
CTX_LIMIT_EVENTS = {"PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit", "SubagentStart"}
DEFAULT_CTX_LIMIT = 2500

def norm_timeout(event, t):
    if event in ("SessionEnd", "Interrupt"):
        return max(1, min(3, 1 if t is None else t))
    return max(1, 600 if t is None else t)

def normalize(event, h):
    if h["type"] == "command":
        out = {"type": "command", "command": h["command"],
               "timeout": norm_timeout(event, h.get("timeout")), "async": bool(h.get("async", False))}
        if h.get("statusMessage") is not None:
            out["statusMessage"] = h["statusMessage"]
        lim = h.get("additionalContextLimit")
        if event in CTX_LIMIT_EVENTS and lim is not None and lim != DEFAULT_CTX_LIMIT:
            out["additionalContextLimit"] = lim
        return out
    if h["type"] == "mcp_tool":
        out = {"type": "mcp_tool", "server": h["server"], "tool": h["tool"], "input": h.get("input", {}),
               "timeout": norm_timeout(event, h.get("timeout"))}
        if h.get("statusMessage") is not None:
            out["statusMessage"] = h["statusMessage"]
        return out
    return None  # prompt/agent hooks are skipped by Codex

def digest(identity):
    s = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(s.encode()).hexdigest()

def compute(hooks_events, key_source):
    rows = []
    for ev, groups in hooks_events.items():
        label = EVENTS[ev]
        for gi, g in enumerate(groups):
            matcher = g.get("matcher") if ev in MATCHER_EVENTS else None
            for hi, h in enumerate(g.get("hooks", [])):
                nh = normalize(ev, h)
                if nh is None:
                    continue
                ident = {"event_name": label, "hooks": [nh]}
                if matcher is not None:
                    ident["matcher"] = matcher
                rows.append((f"{key_source}:{label}:{gi}:{hi}", digest(ident)))
    return rows

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("hooks_json")
    ap.add_argument("--key-source")
    ap.add_argument("--emit-toml", action="store_true", help="print [hooks.state] TOML")
    a = ap.parse_args()
    data = json.load(open(a.hooks_json))
    rows = compute(data["hooks"], a.key_source or a.hooks_json)
    for k, h in rows:
        if a.emit_toml:
            print(f'[hooks.state."{k}"]\ntrusted_hash = "{h}"\n')
        else:
            print(f"{k}\t{h}")
