#!/usr/bin/env python3
"""Make a scratch CODEX_HOME from ~/.codex/config.toml: drop [mcp_servers.*]/[hooks.*], memories=false,
trust the scratch repo, optionally append extra TOML (e.g. our own MCP server)."""
import os, re, sys
dst_home = sys.argv[1]
extra = sys.argv[2] if len(sys.argv) > 2 else None
src = os.path.expanduser("~/.codex/config.toml")
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*$', line)
    if m:
        name = m.group(1)
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if not skip:
        out.append(line)
txt = ''.join(out)
txt = re.sub(r'(?m)^memories\s*=\s*true\s*$', 'memories = false', txt)
assert 'memories = false' in txt, "memories flag not found"
txt += '\n[projects."/tmp/cxu-scratch-mcp-driver/repo"]\ntrust_level = "trusted"\n'
if extra:
    txt += '\n' + open(extra).read()
os.makedirs(dst_home, exist_ok=True)
open(os.path.join(dst_home, 'config.toml'), 'w').write(txt)
print("wrote", os.path.join(dst_home, 'config.toml'))
