import json, sys
p=sys.argv[1]; full = len(sys.argv)>2 and sys.argv[2]=='full'
for i,l in enumerate(open(p)):
    o=json.loads(l)
    t=o.get('type')
    if t=='attachment':
        a=o.get('attachment',{})
        print(i,'ATTACH',json.dumps(a)[:600])
    elif t=='api-request-blob':
        m=o['message']; print(i,'BLOB',m['role'])
        cs=m['content'] if isinstance(m['content'],list) else [{'text':m['content']}]
        for b in cs:
            tx=b.get('text') or json.dumps(b)[:200]
            if full: print('   >>',tx)
            else: print('   >> len',len(tx),':',tx[:200].replace('\n','⏎'),' ... ',tx[-300:].replace('\n','⏎'))
    elif t in ('user','assistant','system'):
        m=o.get('message',{})
        c=m.get('content') if isinstance(m,dict) else None
        s=json.dumps(c)[:400] if c is not None else json.dumps(o)[:400]
        print(i,t.upper(),'meta' if o.get('isMeta') else '',s)
    else:
        print(i,t,json.dumps(o)[:300])
