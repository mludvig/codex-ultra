import json, sys
p=sys.argv[1]
for i,l in enumerate(open(p)):
    o=json.loads(l)
    if o.get('type')=='api-request':
        pr=o.get('params',{})
        keys=list(pr.keys())
        print(i,'keys',keys)
        for k in ('output_config','thinking','model','max_tokens','betas'):
            if k in pr: print('  ',k,json.dumps(pr[k])[:300])
    if o.get('type')=='api-request-shape':
        sh=o['shape']
        tools=sh.get('tools',[])
        names=[t.get('name') for t in tools]
        print(i,'shape tools',len(names), [n for n in names if n and not n.startswith('mcp__')])
        for t in tools:
            if t.get('name')=='Workflow':
                d=t.get('description','')
                print('  Workflow desc len',len(d)); print('  HEAD:',d[:300].replace('\n','⏎')); print('  TAIL:',d[-1200:].replace('\n','⏎'))
        for k in sh:
            if k not in ('tools','system','messages'): print('  shape key',k,json.dumps(sh[k])[:300])
