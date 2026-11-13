import json, sys
for l in open(sys.argv[1]):
    o=json.loads(l)
    if o.get('type')=='api-request-shape':
        for t in o['shape'].get('tools',[]):
            if t.get('name')=='Workflow':
                print(t['description']); sys.exit()
