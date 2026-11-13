import sys, re
src, dst = sys.argv[1], sys.argv[2]
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*$', line)
    if m:
        name = m.group(1)
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if not skip:
        out.append(line)
open(dst, 'w').write(''.join(out))
