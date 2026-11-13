#!/usr/bin/env python3
"""Independent re-implementation (verifier) of Codex 0.167.x hook trust hashes, written from
hooks/src/engine/discovery.rs (append_matcher_groups/hook_hash), protocol/src/hooks.rs (serde names),
config/src/fingerprint.rs (version_for_toml) and hooks/src/engine/plugin_fingerprint.rs.

usage:
  vtrust.py decl <hooks.json|config.toml> <key_source>            -> key<TAB>hash lines
  vtrust.py plugin <plugin_cache_root> <plugin_id>                  -> TOML [hooks.state] rows (decl + content)
  vtrust.py content <dir>                                           -> content hash only
"""
import hashlib, json, os, sys, tomllib

LABEL = {"PreModelRequest": "pre_model_request", "PostModelRequest": "post_model_request",
         "PreToolUse": "pre_tool_use", "PermissionRequest": "permission_request",
         "PostToolUse": "post_tool_use", "PreCompact": "pre_compact", "PostCompact": "post_compact",
         "SessionStart": "session_start", "SessionEnd": "session_end",
         "UserPromptSubmit": "user_prompt_submit", "SubagentStart": "subagent_start",
         "SubagentStop": "subagent_stop", "Stop": "stop", "Interrupt": "interrupt"}
NO_MATCHER = {"PreModelRequest", "PostModelRequest", "UserPromptSubmit", "Stop", "Interrupt"}
CTX = {"PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit", "SubagentStart"}


def timeout(ev, t):
    if ev in ("SessionEnd", "Interrupt"):
        return min(max(1 if t is None else t, 1), 3)
    return max(600 if t is None else t, 1)


def handler_value(ev, h):
    # serde(tag="type"); None options are dropped by the TOML serializer
    if h.get("type") == "command":
        v = {"type": "command", "command": h["command"], "timeout": timeout(ev, h.get("timeout")),
             "async": bool(h.get("async", False))}
        if h.get("statusMessage") is not None:
            v["statusMessage"] = h["statusMessage"]
        lim = h.get("additionalContextLimit") if ev in CTX else None
        if lim is not None and lim != 2500:
            v["additionalContextLimit"] = lim
        return v
    if h.get("type") == "mcp_tool":
        # serde_json is built with arbitrary_precision: numbers inside `input` become
        # {"$serde_json::private::Number": "<text>"} on the way through toml::Value (found live).
        def num(o):
            if isinstance(o, bool) or o is None: return o
            if isinstance(o, (int, float)): return {"$serde_json::private::Number": json.dumps(o)}
            if isinstance(o, dict): return {k: num(x) for k, x in o.items()}
            if isinstance(o, list): return [num(x) for x in o]
            return o
        v = {"type": "mcp_tool", "server": h["server"], "tool": h["tool"], "input": num(h.get("input", {})),
             "timeout": timeout(ev, h.get("timeout"))}
        if h.get("statusMessage") is not None:
            v["statusMessage"] = h["statusMessage"]
        return v
    return None


def sort_all(o):
    if isinstance(o, dict):
        return {k: sort_all(o[k]) for k in sorted(o)}
    if isinstance(o, list):
        return [sort_all(x) for x in o]
    return o


def version_for(value):
    blob = json.dumps(sort_all(value), separators=(",", ":"), ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def decl_rows(events, key_source):
    for ev, groups in events.items():
        for gi, g in enumerate(groups):
            m = None if ev in NO_MATCHER else g.get("matcher")
            for hi, h in enumerate(g.get("hooks", [])):
                hv = handler_value(ev, h)
                if hv is None:
                    continue
                ident = {"event_name": LABEL[ev], "hooks": [hv]}
                if m is not None:
                    ident["matcher"] = m
                yield f"{key_source}:{LABEL[ev]}:{gi}:{hi}", version_for(ident)


def content_hash(root):
    h = hashlib.sha256(b"codex-plugin-bundle-v1")

    def walk(rel):
        full = os.path.join(root, rel) if rel else root
        base = os.path.basename(rel)
        if rel and (base in ("__pycache__", ".venv") or base.endswith((".pyc", ".egg-info"))):
            return
        b = os.fsencode(rel)
        h.update(len(b).to_bytes(8, "little")); h.update(b)
        st = os.lstat(full)
        import stat as S
        if S.S_ISDIR(st.st_mode):
            h.update(b"directory")
            for name in sorted(os.listdir(full), key=os.fsencode):
                walk(os.path.join(rel, name) if rel else name)
        elif S.S_ISREG(st.st_mode):
            data = open(full, "rb").read()
            h.update(b"file"); h.update(len(data).to_bytes(8, "little")); h.update(data)
        else:
            raise SystemExit("unsupported entry " + full)

    walk("")
    return "sha256:" + h.hexdigest()


def load_events(path):
    if path.endswith(".toml"):
        return tomllib.load(open(path, "rb")).get("hooks", {})
    return json.load(open(path))["hooks"]


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "decl":
        ev = {k: v for k, v in load_events(sys.argv[2]).items() if k in LABEL}
        for k, d in decl_rows(ev, sys.argv[3]):
            print(f"{k}\t{d}")
    elif mode == "plugin":
        root, pid = sys.argv[2].rstrip("/"), sys.argv[3]
        ch = content_hash(root)
        ev = load_events(os.path.join(root, "hooks", "hooks.json"))
        no_content = "--decl-only" in sys.argv
        for k, d in decl_rows(ev, f"{pid}:hooks/hooks.json"):
            print(f'[hooks.state."{k}"]\ntrusted_hash = "{d}"')
            if not no_content:
                print(f'trusted_content_hash = "{ch}"')
            print()
    elif mode == "content":
        print(content_hash(sys.argv[2]))
