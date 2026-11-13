import re, sys
# usage: chunk.py file name -> prints the chunk (between '// @bun' markers) whose export{} lists name, grepping for definition of name
src=open(sys.argv[1],encoding='utf-8',errors='replace').read()
name=sys.argv[2]; ctxa=int(sys.argv[3]) if len(sys.argv)>3 else 400
starts=[m.start() for m in re.finditer(r'// @bun @bytecode', src)]+[len(src)]
for i in range(len(starts)-1):
    ch=src[starts[i]:starts[i+1]]
    for m in re.finditer(r'export\{([^}]*)\}', ch):
        names=[x.strip().split(' as ')[-1] for x in m.group(1).split(',')]
        if name in names:
            print(f"== chunk @{starts[i]} len {len(ch)} exports {m.group(1)[:200]}")
            for d in re.finditer(r'(?:var|let|const|function|,)\s*'+re.escape(name)+r'\s*[=(]', ch):
                print('  def @',d.start(),':',ch[max(0,d.start()-80):d.start()+ctxa].replace('\n','\\n'))
