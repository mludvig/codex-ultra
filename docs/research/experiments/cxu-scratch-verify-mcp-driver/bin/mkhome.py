#!/usr/bin/env python3
"""Build a scratch CODEX_HOME: copy ~/.codex/config.toml minus [mcp_servers*]/[hooks*], memories=false,
trust the scratch repo, append extra TOML from argv[2] (optional)."""
import os, re, sys
home = sys.argv[1]
extra = sys.argv[2] if len(sys.argv) > 2 else ""
lines, skip = [], False
for ln in open(os.path.expanduser("~/.codex/config.toml")):
    m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*$', ln)
    if m:
        skip = m.group(1).startswith(("mcp_servers", "hooks"))
    if not skip:
        lines.append(ln)
txt = "".join(lines)
txt, n = re.subn(r'(?m)^memories\s*=\s*true\s*$', 'memories = false', txt)
assert n == 1, "memories flag not replaced"
assert "mcp_servers" not in txt and "[hooks" not in txt
txt += '\n[projects."/tmp/cxu-scratch-verify-mcp-driver/repo"]\ntrust_level = "trusted"\n'
if extra:
    txt += "\n" + extra + "\n"
os.makedirs(home, exist_ok=True)
open(os.path.join(home, "config.toml"), "w").write(txt)
print("ok", home)
