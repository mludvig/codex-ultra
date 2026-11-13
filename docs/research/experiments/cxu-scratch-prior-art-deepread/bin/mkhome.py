import re, sys
src, dst = sys.argv[1], sys.argv[2]
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[([^\]]+)\]\s*$', line)
    if m:
        name = m.group(1).strip()
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if not skip:
        out.append(line)
text = ''.join(out)
if re.search(r'^\[features\]', text, re.M):
    text = re.sub(r'^(\[features\]\s*\n)', r'\1memories = false\n', text, flags=re.M)
    # drop any other memories= line in features
else:
    text += '\n[features]\nmemories = false\n'
open(dst, 'w').write(text)
