import sys, re
# usage: win.py <file> <before> <after> <maxhits> <regex>
f, b, a, mx, pat = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
data = open(f, 'rb').read().decode('utf-8', 'replace')
n = 0
for m in re.finditer(pat, data):
    s = max(0, m.start()-b); e = min(len(data), m.end()+a)
    print(f'--- @{m.start()}')
    print(data[s:e])
    n += 1
    if n >= mx: break
print(f'[hits shown: {n}]')
