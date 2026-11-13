import re, sys
src = open(sys.argv[1], encoding='utf-8', errors='replace').read()
pat = sys.argv[2]; before=int(sys.argv[3]); after=int(sys.argv[4]); maxn=int(sys.argv[5]) if len(sys.argv)>5 else 5
n=0
for m in re.finditer(pat, src):
    print(f"=== @{m.start()} ===")
    print(src[max(0,m.start()-before):m.end()+after])
    n+=1
    if n>=maxn: break
