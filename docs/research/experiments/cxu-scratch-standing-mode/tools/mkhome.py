# usage: python3 -I mkhome.py <dst_home_dir> [repo_dir ...]
# Copies ~/.codex/config.toml minus [mcp_servers.*]/[hooks.*], sets features.memories=false,
# trusts the given repo dirs. Never writes to ~/.codex.
import sys, re, os
src = os.path.expanduser("~/.codex/config.toml")
dst = sys.argv[1]
os.makedirs(dst, exist_ok=True)
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*$', line)
    if m:
        name = m.group(1)
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if not skip:
        if re.match(r'^\s*memories\s*=', line):
            line = "memories = false\n"
        out.append(line)
txt = ''.join(out)
assert "memories = false" in txt
for repo in sys.argv[2:]:
    txt += f'\n[projects."{repo}"]\ntrust_level = "trusted"\n'
open(os.path.join(dst, "config.toml"), "w").write(txt)
print("wrote", os.path.join(dst, "config.toml"))
