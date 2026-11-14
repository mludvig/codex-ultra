#!/usr/bin/env python3
"""Offline trust hashes for an installed .codex-plugin plugin's hooks (Codex 0.167.x; ported from the standing-mode experiment).
content hash: hooks/src/engine/plugin_fingerprint.rs (DFS over the cache dir, sorted names,
skipping __pycache__/.venv/*.pyc/*.egg-info). declaration hash: same as hookhash.py.
usage: plughash.py <plugin_cache_root> <plugin>@<mkt> [--emit-toml]"""
import hashlib, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hookhash

def content_hash(root):
    h = hashlib.sha256(b"codex-plugin-bundle-v1")
    pending = [root]
    while pending:
        path = pending.pop()
        rel = os.path.relpath(path, root) if path != root else ""
        base = os.path.basename(rel) if rel else ""
        if base in ("__pycache__", ".venv") or base.endswith(".pyc") or base.endswith(".egg-info"):
            continue
        name = rel.encode()
        h.update(struct.pack("<Q", len(name))); h.update(name)
        if os.path.isdir(path) and not os.path.islink(path):
            h.update(b"directory")
            entries = sorted(os.listdir(path), key=os.fsencode)
            pending.extend(os.path.join(path, e) for e in reversed(entries))
        elif os.path.isfile(path) and not os.path.islink(path):
            data = open(path, "rb").read()
            h.update(b"file"); h.update(struct.pack("<Q", len(data))); h.update(data)
        else:
            raise SystemExit(f"unsupported entry {path}")
    return "sha256:" + h.hexdigest()

if __name__ == "__main__":
    root, pid = sys.argv[1].rstrip("/"), sys.argv[2]
    ch = content_hash(root)
    events = json.load(open(os.path.join(root, "hooks", "hooks.json")))["hooks"]
    for k, d in hookhash.compute(events, f"{pid}:hooks/hooks.json"):
        if "--emit-toml" in sys.argv:
            print(f'[hooks.state."{k}"]\ntrusted_hash = "{d}"\ntrusted_content_hash = "{ch}"\n')
        else:
            print(k, d, ch)
