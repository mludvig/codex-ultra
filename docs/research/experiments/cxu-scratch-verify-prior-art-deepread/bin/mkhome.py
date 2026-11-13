import re, sys
src, dst, repo = sys.argv[1], sys.argv[2], sys.argv[3]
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
text = ''.join(out)
if not re.search(r'^\[features\]', text, re.M):
    text += '\n[features]\nmemories = false\n'
text += f'\n[projects."{repo}"]\ntrust_level = "trusted"\n'
open(dst, 'w').write(text)
