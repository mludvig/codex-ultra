# Summarise a Claude Code transcript jsonl: attachments, meta user msgs, api blobs, effort, tools
import json, sys, hashlib
p=sys.argv[1]; full = 'full' in sys.argv[2:]
for i,l in enumerate(open(p)):
    o=json.loads(l); t=o.get('type')
    if t=='attachment':
        a=o.get('attachment',{}); print(i,'ATTACH',json.dumps(a)[:300])
    elif t=='user':
        m=o.get('message',{}); c=m.get('content')
        s=c if isinstance(c,str) else json.dumps(c)
        print(i,'USER','meta' if o.get('isMeta') else 'real', 'len',len(s), s[:160].replace('\n','⏎'))
    elif t=='api-request-blob':
        m=o['message']; cs=m['content'] if isinstance(m['content'],list) else [{'type':'text','text':m['content']}]
        for b in cs:
            tx=b.get('text') if b.get('type')=='text' else json.dumps(b)[:200]
            tx = tx or ''
            if full: print(i,'BLOB',m['role'],'>>',tx)
            else: print(i,'BLOB',m['role'],'len',len(tx),':',tx[:120].replace('\n','⏎'),' ... ',tx[-160:].replace('\n','⏎'))
    elif t=='api-request':
        pr=o.get('params',{}); print(i,'API-REQ model',pr.get('model'),'output_config',json.dumps(pr.get('output_config')),'thinking',json.dumps(pr.get('thinking'))[:80])
    elif t=='api-request-shape':
        sh=o['shape']; names=[x.get('name') for x in sh.get('tools',[])]
        wf=[x for x in sh.get('tools',[]) if x.get('name')=='Workflow']
        h=hashlib.sha256(wf[0]['description'].encode()).hexdigest()[:16] if wf else None
        print(i,'SHAPE tools',len(names),[n for n in names if n and not n.startswith('mcp__')],'Workflow-desc-sha',h)
