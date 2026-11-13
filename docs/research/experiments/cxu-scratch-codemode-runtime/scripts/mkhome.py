# usage: python3 -I mkhome.py DEST_HOME [extra toml lines file]
# Copies ~/.codex/config.toml, strips [mcp_servers.*] and [hooks.*] tables, sets features.memories=false,
# trusts the scratch workspaces. Never writes to ~/.codex.
import sys, os, re
src = os.path.expanduser('~/.codex/config.toml')
dst = sys.argv[1]
os.makedirs(dst, exist_ok=True)
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[([^\]]+)\]\s*$', line)
    if m:
        name = m.group(1).strip()
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if skip:
        continue
    if re.match(r'^\s*memories\s*=', line):
        line = 'memories = false\n'
    out.append(line)
txt = ''.join(out)
assert 'mcp_servers' not in txt and '[hooks' not in txt and 'memories = false' in txt
txt += '\n'
for ws in ['/tmp/cxu-scratch-codemode-runtime/ws', '/tmp/cxu-scratch-codemode-runtime/repo']:
    txt += f'[projects."{ws}"]\ntrust_level = "trusted"\n\n'
if len(sys.argv) > 2:
    txt += open(sys.argv[2]).read()
open(os.path.join(dst, 'config.toml'), 'w').write(txt)
print('wrote', os.path.join(dst, 'config.toml'))
