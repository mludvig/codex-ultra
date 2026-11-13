import re, sys
# usage: ctx.py file regex before after [maxhits]
src = open(sys.argv[1], encoding='utf-8', errors='replace').read()
pat = re.compile(sys.argv[2])
b = int(sys.argv[3]); a = int(sys.argv[4]); mx = int(sys.argv[5]) if len(sys.argv)>5 else 20
n=0
for m in pat.finditer(src):
    n+=1
    if n>mx: break
    print(f"----- @{m.start()} -----")
    print(src[max(0,m.start()-b):m.end()+a])
print(f"[total shown {min(n,mx)}]")
