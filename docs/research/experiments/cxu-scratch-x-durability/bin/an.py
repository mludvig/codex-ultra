# usage: python3 -I an.py LABEL...   summarise a dr/esc run: root turns, child threads (label, tokens, fate), journal
import glob, json, os, sys, collections
X = '/tmp/cxu-scratch-x-durability'
for L in sys.argv[1:]:
    H, W = X + '/homes/' + L, X + '/w/' + L
    lab = {}; jr = {}
    for j in sorted(glob.glob(W + '/.cxu/runs/*/journal.jsonl')):
        rid = j.split('/')[-2]; ents = [json.loads(x) for x in open(j) if x.strip()]
        jr[rid] = ents
        for e in ents:
            if e.get('agentId'): lab[e['agentId']] = e.get('label') or lab.get(e['agentId'])
    print('=' * 20, L)
    for rid, ents in jr.items():
        c = collections.Counter(e['type'] for e in ents)
        print('journal', rid, dict(c), 'adopted via', [e.get('via') for e in ents if e['type'] == 'adopted'],
              'launched', [(e.get('attempt'), e.get('resumed'), e.get('runtime')) for e in ents if e['type'] == 'launched'])
        rj = W + '/.cxu/runs/' + rid + '/result.json'
        if os.path.exists(rj):
            r = json.load(open(rj)); print('  result.json stats', json.dumps(r.get('stats'))[:400])
    roots, kids = [], []
    for f in sorted(glob.glob(H + '/sessions/**/*.jsonl', recursive=True)):
        rows = [json.loads(x) for x in open(f) if x.strip()]
        meta = rows[0]['payload']; tok = 0; done = 0; abort = 0; last = ''; t0 = rows[0].get('timestamp', '')[11:19]; turns = []
        for o in rows:
            p = o.get('payload', {})
            if p.get('type') == 'token_count' and p.get('info'): tok = p['info']['total_token_usage']['total_tokens']
            if p.get('type') == 'task_complete': done += 1; last = (p.get('last_agent_message') or '')[:160]
            if p.get('type') == 'turn_aborted': abort += 1
            if p.get('type') == 'task_started': turns.append(((p.get('turn_attribution') or {}).get('turn_trigger'), o['timestamp'][11:19]))
        rec = dict(path=meta.get('agent_path'), t0=t0, tok=tok, complete=done, aborted=abort, last=last, turns=turns, id=meta['id'][-6:])
        (kids if meta.get('parent_thread_id') else roots).append(rec)
    for r in roots: print('ROOT', r['id'], 'tok', r['tok'], 'turns', r['turns'], 'aborted', r['aborted'])
    per = collections.defaultdict(list)
    for k in kids: per[lab.get(k['path'], '?')].append(k)
    tot = sum(k['tok'] for k in kids)
    print('children', len(kids), 'child tokens', tot)
    for l in sorted(per):
        for k in per[l]: print('  ', l, k['path'], k['t0'], 'tok', k['tok'], 'turns', len(k['turns']), 'complete', k['complete'], 'aborted', k['aborted'], '|', k['last'][:90].replace('\n', ' '))
