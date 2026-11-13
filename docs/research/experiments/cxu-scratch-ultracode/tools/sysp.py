import json, sys
for l in open(sys.argv[1]):
    o=json.loads(l)
    if o.get('type')=='api-request-shape':
        for b in o['shape'].get('system',[]): print(b.get('text',''))
        print('=====MSGS=====')
        for m in o['shape'].get('messages',[]):
            c=m['content']
            if isinstance(c,str): print(m['role'],':',c)
            else:
                for b in c: print(m['role'],':',b.get('text',json.dumps(b)))
        sys.exit()
